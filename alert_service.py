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


def send_email(subject: str, body: str):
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
                        subject = f"[一级告警] 风机{turbine_id} {param_key}超阈值"
                        body = f"<h3>一级告警</h3><p>{alert_data['message']}</p><p>时间: {now.isoformat()}</p>"
                        send_email(subject, body)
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
            subject = f"[二级告警] 风机{turbine_id} 健康评分{score}，需立即维护"
            body = (
                f"<h3>二级告警 - 健康评分过低</h3>"
                f"<p>风机: {turbine_id}</p>"
                f"<p>健康评分: {score}</p>"
                f"<p>铁磁颗粒贡献: {health_result['ferromagnetic_contribution']}</p>"
                f"<p>酸值贡献: {health_result['acid_contribution']}</p>"
                f"<p>时间: {datetime.utcnow().isoformat()}</p>"
            )
            send_email(subject, body)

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
                    subject = f"[三级告警] 风机{turbine_id} 水分含量{moisture}ppm持续上升"
                    body = (
                        f"<h3>三级告警 - 水分含量持续上升</h3>"
                        f"<p>风机: {turbine_id}</p>"
                        f"<p>当前水分: {moisture}ppm</p>"
                        f"<p>阈值: {config.ALERT_LEVEL_3_MOISTURE_PPM}ppm</p>"
                        f"<p>趋势: 持续上升</p>"
                        f"<p>时间: {datetime.utcnow().isoformat()}</p>"
                    )
                    send_email(subject, body)


_work_order_counter = 0


def _generate_work_order(turbine_id: str, score: float, reading: dict):
    global _work_order_counter
    _work_order_counter += 1
    order_id = f"WO-{datetime.utcnow().strftime('%Y%m%d')}-{_work_order_counter:04d}"
    spare_parts = health_model.recommend_spare_parts(turbine_id, reading)
    priority = "紧急" if score < 40 else "高"

    reason = f"健康评分{score}，低于阈值{config.ALERT_LEVEL_2_THRESHOLD}"
    influx_service.write_work_order(turbine_id, order_id, score, reason, spare_parts, priority)
