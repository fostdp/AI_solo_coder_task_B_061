import json
import asyncio
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime
from collections import defaultdict
from typing import Optional
import redis.asyncio as aioredis
import config
import influx_service
import health_evaluator

_threshold_exceed_start: dict[str, dict[str, datetime]] = defaultdict(dict)
_moisture_history: dict[str, list[float]] = defaultdict(list)
_active_alerts: dict[str, dict] = {}

_ws_connections: list = []

_redis_client: aioredis.Redis = None
_health_pubsub: aioredis.client.PubSub = None
_sensor_pubsub: aioredis.client.PubSub = None
_health_task: asyncio.Task = None
_sensor_task: asyncio.Task = None


_EMAIL_QUEUE_KEY = "wind:email_queue"
_EMAIL_QUEUE_PROCESSING_KEY = "wind:email_queue_processing"
_email_queue_task: asyncio.Task = None
_MAX_RETRIES = 3


class EmailQueue:
    def __init__(self):
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def set_loop(self, loop: asyncio.AbstractEventLoop):
        self._loop = loop

    async def enqueue(self, subject: str, body: str):
        if _redis_client is None:
            _send_email_raw(subject, body)
            return
        payload = json.dumps({
            "subject": subject,
            "body": body,
            "retries": 0,
            "created_at": datetime.utcnow().isoformat(),
        })
        await _redis_client.rpush(_EMAIL_QUEUE_KEY, payload)

    async def process_queue(self):
        while True:
            try:
                payload_str = await _redis_client.blpop(_EMAIL_QUEUE_KEY, timeout=5)
                if payload_str is None:
                    continue
                _, raw = payload_str
                item = json.loads(raw)
                success = _send_email_raw(item["subject"], item["body"])
                if not success and item.get("retries", 0) < _MAX_RETRIES:
                    item["retries"] = item.get("retries", 0) + 1
                    await _redis_client.rpush(_EMAIL_QUEUE_KEY, json.dumps(item))
                    print(f"[alarm_dispatcher] Email queued for retry ({item['retries']}/{_MAX_RETRIES}): {item['subject']}")
                elif not success:
                    print(f"[alarm_dispatcher] Email permanently failed after {_MAX_RETRIES} retries: {item['subject']}")
            except asyncio.CancelledError:
                break
            except Exception as e:
                print(f"[alarm_dispatcher] Email queue error: {e}")
                await asyncio.sleep(1)


_email_queue = EmailQueue()


class EmailAggregator:
    def __init__(self):
        self._pending: dict[str, list[dict]] = defaultdict(list)
        self._timers: dict[str, asyncio.TimerHandle] = {}
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def set_loop(self, loop: asyncio.AbstractEventLoop):
        self._loop = loop

    def enqueue(self, level: int, alert_type: str, subject_prefix: str, entries: list[dict]):
        if not self._loop:
            self._loop = asyncio.get_event_loop()
        key = f"L{level}_{alert_type}"
        self._pending[key].extend(entries)
        if key in self._timers:
            self._timers[key].cancel()
        window = config._g("alert.email_aggregation_window", 60)
        self._timers[key] = self._loop.call_later(
            window, self._flush, key, subject_prefix
        )

    def _flush(self, key: str, subject_prefix: str):
        entries = self._pending.pop(key, [])
        self._timers.pop(key, None)
        if not entries:
            return
        level = entries[0].get("level", 1)
        level_text = {1: "一级", 2: "二级", 3: "三级"}.get(level, "")
        turbine_ids = sorted(set(e.get("turbine_id", "") for e in entries))
        subject = f"[{level_text}告警聚合] {subject_prefix} - 涉及{len(turbine_ids)}台风机"
        body_parts = [f"<h3>{level_text}告警聚合报告</h3>"]
        body_parts.append(f"<p>告警数量: {len(entries)}</p>")
        body_parts.append(f"<p>涉及风机: {', '.join(turbine_ids[:20])}{'...' if len(turbine_ids) > 20 else ''}</p>")
        body_parts.append("<table border='1' cellpadding='4' cellspacing='0' style='border-collapse:collapse;'>")
        body_parts.append("<tr><th>风机</th><th>参数</th><th>值</th><th>阈值</th><th>时间</th></tr>")
        for e in entries[:50]:
            body_parts.append(
                f"<tr><td>{e.get('turbine_id','')}</td><td>{e.get('parameter','')}</td>"
                f"<td>{e.get('value','')}</td><td>{e.get('threshold','')}</td>"
                f"<td>{e.get('timestamp','')}</td></tr>"
            )
        body_parts.append("</table>")
        if len(entries) > 50:
            body_parts.append(f"<p>... 仅显示前50条，共{len(entries)}条</p>")
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(
                _email_queue.enqueue(subject, "".join(body_parts)), self._loop
            )
        else:
            _send_email_raw(subject, "".join(body_parts))


_email_aggregator = EmailAggregator()


def register_ws(websocket):
    _ws_connections.append(websocket)


def unregister_ws(websocket):
    if websocket in _ws_connections:
        _ws_connections.remove(websocket)


async def broadcast_alert(alert_data: dict):
    dead = []
    for ws in _ws_connections:
        try:
            await ws.send_json(alert_data)
        except Exception:
            dead.append(ws)
    for ws in dead:
        unregister_ws(ws)

    if _redis_client is not None:
        channel = config.REDIS_CH_ALERT()
        await _redis_client.publish(channel, json.dumps(alert_data))


def _send_email_raw(subject: str, body: str) -> bool:
    try:
        msg = MIMEMultipart()
        msg["From"] = config.SMTP_FROM()
        msg["To"] = ", ".join(config.SMTP_TO())
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "html", "utf-8"))
        with smtplib.SMTP(config.SMTP_HOST(), config.SMTP_PORT()) as server:
            server.starttls()
            server.login(config.SMTP_USER(), config.SMTP_PASSWORD())
            server.sendmail(config.SMTP_FROM(), config.SMTP_TO(), msg.as_string())
        return True
    except Exception as e:
        print(f"[alarm_dispatcher] Email send failed: {e}")
        return False


def init_email_aggregator(loop: asyncio.AbstractEventLoop):
    _email_aggregator.set_loop(loop)
    _email_queue.set_loop(loop)


async def _process_sensor_reading(reading: dict):
    turbine_id = reading["turbine_id"]
    now = datetime.utcnow()

    thresholds = config.get_sensor_thresholds(turbine_id)
    level1_duration = config.ALERT_LEVEL_1_DURATION()
    level3_moisture = config.ALERT_LEVEL_3_MOISTURE_PPM()

    await _check_level1_alerts(turbine_id, reading, now, thresholds, level1_duration)
    await _check_level3_alert(turbine_id, reading, level3_moisture)


async def _process_health_event(event: dict):
    health_result = event.get("data", {})
    sensor_reading = event.get("sensor_reading", {})
    turbine_id = health_result.get("turbine_id", "")
    level2_threshold = config.ALERT_LEVEL_2_THRESHOLD()

    await _check_level2_alert(turbine_id, health_result, sensor_reading, level2_threshold)


async def _check_level1_alerts(turbine_id: str, reading: dict, now: datetime, thresholds: dict, level1_duration: int):
    for param_key, thresh in thresholds.items():
        value = reading.get(param_key)
        if value is None:
            continue
        critical = thresh.get("critical", float("inf"))
        if value > critical:
            key = f"{turbine_id}_{param_key}"
            if key not in _threshold_exceed_start[turbine_id]:
                _threshold_exceed_start[turbine_id][key] = now
            else:
                duration = (now - _threshold_exceed_start[turbine_id][key]).total_seconds()
                if duration >= level1_duration:
                    alert_key = f"L1_{key}"
                    if alert_key not in _active_alerts:
                        alert_data = {
                            "turbine_id": turbine_id,
                            "level": 1,
                            "alert_type": "threshold_exceeded",
                            "message": f"风机{turbine_id} {param_key}超阈值持续10分钟: {value} > {critical}",
                            "parameter": param_key,
                            "value": value,
                            "threshold": critical,
                            "timestamp": now.isoformat(),
                        }
                        _active_alerts[alert_key] = alert_data
                        influx_service.write_alert(
                            turbine_id, 1, "threshold_exceeded",
                            alert_data["message"], param_key, value, critical,
                        )
                        await broadcast_alert(alert_data)
                        _email_aggregator.enqueue(
                            1, "threshold_exceeded",
                            "参数超阈值持续10分钟",
                            [{"turbine_id": turbine_id, "level": 1, "parameter": param_key,
                              "value": value, "threshold": critical,
                              "timestamp": now.isoformat()}],
                        )
        else:
            key = f"{turbine_id}_{param_key}"
            if key in _threshold_exceed_start[turbine_id]:
                del _threshold_exceed_start[turbine_id][key]
            alert_key = f"L1_{key}"
            if alert_key in _active_alerts:
                del _active_alerts[alert_key]


async def _check_level2_alert(turbine_id: str, health_result: dict, reading: dict, level2_threshold: float):
    score = health_result.get("score", 100)
    if score < level2_threshold:
        alert_key = f"L2_{turbine_id}"
        if alert_key not in _active_alerts:
            alert_data = {
                "turbine_id": turbine_id,
                "level": 2,
                "alert_type": "health_score_low",
                "message": f"风机{turbine_id} 健康评分低于{level2_threshold}: {score}",
                "parameter": "health_score",
                "value": score,
                "threshold": level2_threshold,
                "timestamp": datetime.utcnow().isoformat(),
            }
            _active_alerts[alert_key] = alert_data
            influx_service.write_alert(
                turbine_id, 2, "health_score_low",
                alert_data["message"], "health_score", score, level2_threshold,
            )
            await broadcast_alert(alert_data)
            _email_aggregator.enqueue(
                2, "health_score_low",
                f"健康评分低于{level2_threshold}",
                [{"turbine_id": turbine_id, "level": 2, "parameter": "health_score",
                  "value": score, "threshold": level2_threshold,
                  "timestamp": datetime.utcnow().isoformat()}],
            )
            _generate_work_order(turbine_id, score, reading)
    else:
        alert_key = f"L2_{turbine_id}"
        if alert_key in _active_alerts:
            del _active_alerts[alert_key]


async def _check_level3_alert(turbine_id: str, reading: dict, level3_moisture: float):
    moisture = reading.get("moisture_content", 0)
    _moisture_history[turbine_id].append(moisture)
    if len(_moisture_history[turbine_id]) > 20:
        _moisture_history[turbine_id] = _moisture_history[turbine_id][-20:]

    if moisture > level3_moisture:
        hist = _moisture_history[turbine_id]
        if len(hist) >= 3:
            is_rising = all(hist[i] < hist[i + 1] for i in range(len(hist) - 3, len(hist) - 1))
            if is_rising:
                alert_key = f"L3_{turbine_id}"
                if alert_key not in _active_alerts:
                    alert_data = {
                        "turbine_id": turbine_id,
                        "level": 3,
                        "alert_type": "moisture_critical_rising",
                        "message": f"风机{turbine_id} 水分含量{moisture}ppm超过{level3_moisture}且持续上升",
                        "parameter": "moisture_content",
                        "value": moisture,
                        "threshold": level3_moisture,
                        "timestamp": datetime.utcnow().isoformat(),
                    }
                    _active_alerts[alert_key] = alert_data
                    influx_service.write_alert(
                        turbine_id, 3, "moisture_critical_rising",
                        alert_data["message"], "moisture_content", moisture,
                        level3_moisture,
                    )
                    await broadcast_alert(alert_data)
                    _email_aggregator.enqueue(
                        3, "moisture_critical_rising",
                        "水分含量超标且持续上升",
                        [{"turbine_id": turbine_id, "level": 3, "parameter": "moisture_content",
                          "value": moisture, "threshold": level3_moisture,
                          "timestamp": datetime.utcnow().isoformat()}],
                    )
    else:
        alert_key = f"L3_{turbine_id}"
        if alert_key in _active_alerts:
            del _active_alerts[alert_key]


_work_order_counter = 0


def _generate_work_order(turbine_id: str, score: float, reading: dict):
    global _work_order_counter
    _work_order_counter += 1
    order_id = f"WO-{datetime.utcnow().strftime('%Y%m%d')}-{_work_order_counter:04d}"
    spare_parts = health_evaluator.recommend_spare_parts(turbine_id, reading)
    priority = "紧急" if score < 40 else "高"
    reason = f"健康评分{score}，低于阈值{config.ALERT_LEVEL_2_THRESHOLD()}"
    influx_service.write_work_order(turbine_id, order_id, score, reason, spare_parts, priority)


async def _sensor_listener():
    channel = config.REDIS_CH_SENSOR()
    await _sensor_pubsub.subscribe(channel)
    print(f"[alarm_dispatcher] Subscribed to sensor channel: {channel}")
    try:
        async for message in _sensor_pubsub.listen():
            if message["type"] == "message":
                try:
                    reading = json.loads(message["data"])
                    await _process_sensor_reading(reading)
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    print(f"[alarm_dispatcher] Sensor processing error: {e}")
    except asyncio.CancelledError:
        pass
    finally:
        await _sensor_pubsub.unsubscribe(channel)


async def _health_listener():
    channel = config.REDIS_CH_HEALTH()
    await _health_pubsub.subscribe(channel)
    print(f"[alarm_dispatcher] Subscribed to health channel: {channel}")
    try:
        async for message in _health_pubsub.listen():
            if message["type"] == "message":
                try:
                    event = json.loads(message["data"])
                    await _process_health_event(event)
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    print(f"[alarm_dispatcher] Health processing error: {e}")
    except asyncio.CancelledError:
        pass
    finally:
        await _health_pubsub.unsubscribe(channel)


async def start(loop: asyncio.AbstractEventLoop):
    global _redis_client, _sensor_pubsub, _health_pubsub, _sensor_task, _health_task, _email_queue_task
    _redis_client = aioredis.from_url(config.REDIS_URL(), decode_responses=True)
    _sensor_pubsub = _redis_client.pubsub()
    _health_pubsub = _redis_client.pubsub()

    _sensor_task = loop.create_task(_sensor_listener())
    _health_task = loop.create_task(_health_listener())
    _email_queue_task = loop.create_task(_email_queue.process_queue())
    print("[alarm_dispatcher] Started (email queue active)")


async def stop():
    global _redis_client, _sensor_pubsub, _health_pubsub, _sensor_task, _health_task, _email_queue_task
    for task in [_sensor_task, _health_task, _email_queue_task]:
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
    for ps in [_sensor_pubsub, _health_pubsub]:
        if ps:
            await ps.close()
    if _redis_client:
        await _redis_client.close()
        _redis_client = None
    print("[alarm_dispatcher] Stopped")
