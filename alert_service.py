import asyncio
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime
from collections import defaultdict
from typing import Optional
import config
import influx_service
import health_model

_threshold_exceed_start: dict[str, dict[str, datetime]] = defaultdict(dict)
_moisture_history: dict[str, list[float]] = defaultdict(list)
_active_alerts: dict[str, dict] = {}

_ws_connections: list = []


class EmailAggregator:
    def __init__(self):
        self._pending: dict[str, list[dict]] = defaultdict(list)
        self._timers: dict[str, asyncio.TimerHandle] = {}
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._window = 60

    def set_loop(self, loop: asyncio.AbstractEventLoop):
        self._loop = loop

    def enqueue(self, level: int, alert_type: str, subject_prefix: str, entries: list[dict]):
        if not self._loop:
            self._loop = asyncio.get_event_loop()
        key = f"L{level}_{alert_type}"
        self._pending[key].extend(entries)
        if key in self._timers:
            self._timers[key].cancel()
        self._timers[key] = self._loop.call_later(
            self._window, self._flush, key, subject_prefix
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


def _send_email_raw(subject: str, body: str):
    try:
        msg = MIMEMultipart()
        msg["From"] = config.SMTP_FROM
        msg["To"] = ", ".join(config.SMTP_TO)
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "html", "utf-8"))
        with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT) as server:
            server.starttls()
            server.login(config.SMTP_USER, config.SMTP_PASSWORD)
            server.sendmail(config.SMTP_FROM, config.SMTP_TO, msg.as_string())
    except Exception as e:
        print(f"Email send failed: {e}")


def init_email_aggregator(loop: asyncio.AbstractEventLoop):
    _email_aggregator.set_loop(loop)


async def process_reading(reading: dict):
    turbine_id = reading["turbine_id"]
    now = datetime.utcnow()

    influx_service.write_sensor_data(reading)

    health_result = health_model.calculate_health_score(
        turbine_id,
        reading["ferromagnetic_particles"],
        reading["acid_value"],
    )

    await _check_level1_alerts(turbine_id, reading, now)
    await _check_level2_alert(turbine_id, health_result, reading)
    await _check_level3_alert(turbine_id, reading)


async def _check_level1_alerts(turbine_id: str, reading: dict, now: datetime):
    for param, thresholds in config.SENSOR_THRESHOLDS.items():
        param_key = param
        value = reading.get(param_key)
        if value is None:
            continue
        if value > thresholds["critical"]:
            key = f"{turbine_id}_{param_key}"
            if key not in _threshold_exceed_start[turbine_id]:
                _threshold_exceed_start[turbine_id][key] = now
            else:
                duration = (now - _threshold_exceed_start[turbine_id][key]).total_seconds()
                if duration >= config.ALERT_LEVEL_1_DURATION:
                    alert_key = f"L1_{key}"
                    if alert_key not in _active_alerts:
                        alert_data = {
                            "turbine_id": turbine_id,
                            "level": 1,
                            "alert_type": "threshold_exceeded",
                            "message": f"风机{turbine_id} {param_key}超阈值持续10分钟: {value} > {thresholds['critical']}",
                            "parameter": param_key,
                            "value": value,
                            "threshold": thresholds["critical"],
                            "timestamp": now.isoformat(),
                        }
                        _active_alerts[alert_key] = alert_data
                        influx_service.write_alert(
                            turbine_id, 1, "threshold_exceeded",
                            alert_data["message"], param_key, value, thresholds["critical"],
                        )
                        await broadcast_alert(alert_data)
                        _email_aggregator.enqueue(
                            1, "threshold_exceeded",
                            f"参数超阈值持续10分钟",
                            [{"turbine_id": turbine_id, "level": 1, "parameter": param_key,
                              "value": value, "threshold": thresholds["critical"],
                              "timestamp": now.isoformat()}],
                        )
        else:
            key = f"{turbine_id}_{param_key}"
            if key in _threshold_exceed_start[turbine_id]:
                del _threshold_exceed_start[turbine_id][key]


async def _check_level2_alert(turbine_id: str, health_result: dict, reading: dict):
    score = health_result["score"]
    if score < config.ALERT_LEVEL_2_THRESHOLD:
        alert_key = f"L2_{turbine_id}"
        if alert_key not in _active_alerts:
            alert_data = {
                "turbine_id": turbine_id,
                "level": 2,
                "alert_type": "health_score_low",
                "message": f"风机{turbine_id} 健康评分低于60: {score}",
                "parameter": "health_score",
                "value": score,
                "threshold": config.ALERT_LEVEL_2_THRESHOLD,
                "timestamp": datetime.utcnow().isoformat(),
            }
            _active_alerts[alert_key] = alert_data
            influx_service.write_alert(
                turbine_id, 2, "health_score_low",
                alert_data["message"], "health_score", score, config.ALERT_LEVEL_2_THRESHOLD,
            )
            await broadcast_alert(alert_data)
            _email_aggregator.enqueue(
                2, "health_score_low",
                "健康评分低于60",
                [{"turbine_id": turbine_id, "level": 2, "parameter": "health_score",
                  "value": score, "threshold": config.ALERT_LEVEL_2_THRESHOLD,
                  "timestamp": datetime.utcnow().isoformat()}],
            )

            _generate_work_order(turbine_id, score, reading)
    else:
        alert_key = f"L2_{turbine_id}"
        if alert_key in _active_alerts:
            del _active_alerts[alert_key]


async def _check_level3_alert(turbine_id: str, reading: dict):
    moisture = reading.get("moisture_content", 0)
    _moisture_history[turbine_id].append(moisture)
    if len(_moisture_history[turbine_id]) > 20:
        _moisture_history[turbine_id] = _moisture_history[turbine_id][-20:]

    if moisture > config.ALERT_LEVEL_3_MOISTURE_PPM:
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
                        "message": f"风机{turbine_id} 水分含量{moisture}ppm超过500且持续上升",
                        "parameter": "moisture_content",
                        "value": moisture,
                        "threshold": config.ALERT_LEVEL_3_MOISTURE_PPM,
                        "timestamp": datetime.utcnow().isoformat(),
                    }
                    _active_alerts[alert_key] = alert_data
                    influx_service.write_alert(
                        turbine_id, 3, "moisture_critical_rising",
                        alert_data["message"], "moisture_content", moisture,
                        config.ALERT_LEVEL_3_MOISTURE_PPM,
                    )
                    await broadcast_alert(alert_data)
                    _email_aggregator.enqueue(
                        3, "moisture_critical_rising",
                        "水分含量超标且持续上升",
                        [{"turbine_id": turbine_id, "level": 3, "parameter": "moisture_content",
                          "value": moisture, "threshold": config.ALERT_LEVEL_3_MOISTURE_PPM,
                          "timestamp": datetime.utcnow().isoformat()}],
                    )


_work_order_counter = 0


def _generate_work_order(turbine_id: str, score: float, reading: dict):
    global _work_order_counter
    _work_order_counter += 1
    order_id = f"WO-{datetime.utcnow().strftime('%Y%m%d')}-{_work_order_counter:04d}"
    spare_parts = health_model.recommend_spare_parts(turbine_id, reading)
    priority = "紧急" if score < 40 else "高"

    reason = f"健康评分{score}，低于阈值{config.ALERT_LEVEL_2_THRESHOLD}"
    influx_service.write_work_order(turbine_id, order_id, score, reason, spare_parts, priority)
