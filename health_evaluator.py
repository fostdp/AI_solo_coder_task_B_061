import json
import asyncio
import statistics
from collections import defaultdict, deque
from datetime import datetime
import redis.asyncio as aioredis
import config
import influx_service

_windows: dict[str, dict] = {}

_ferrous_windows: dict[str, deque] = {}
_acid_windows: dict[str, deque] = {}
_median_buffers_ferrous: dict[str, deque] = {}
_median_buffers_acid: dict[str, deque] = {}

_redis_client: aioredis.Redis = None
_pubsub: aioredis.client.PubSub = None
_task: asyncio.Task = None


def _get_window(turbine_id: str, name: str, maxlen: int) -> deque:
    key = f"{turbine_id}_{name}"
    if key not in _windows:
        _windows[key] = deque(maxlen=maxlen)
    return _windows[key]


def _sigma_filter(raw_value: float, window: deque, sigma_threshold: float) -> float:
    if len(window) < 5:
        return raw_value
    values = list(window)
    mean = statistics.mean(values)
    stdev = statistics.stdev(values)
    if stdev == 0:
        return raw_value
    z_score = abs(raw_value - mean) / stdev
    if z_score > sigma_threshold:
        return mean
    return raw_value


def _median_filter(value: float, buffer: deque) -> float:
    buffer.append(value)
    if len(buffer) < 3:
        return value
    return statistics.median(buffer)


def calculate_health_score(turbine_id: str, ferromagnetic_particles: float, acid_value: float) -> dict:
    mc = config.get_model_config(turbine_id)

    window_size = mc.get("health_window_size", 20)
    weight_ferrous = mc.get("health_weight_ferrous", 0.6)
    weight_acid = mc.get("health_weight_acid", 0.4)
    ferrous_coeff = mc.get("ferrous_rate_coefficient", 10)
    acid_coeff = mc.get("acid_rate_coefficient", 40)
    sigma_threshold = mc.get("sigma_threshold", 3.0)
    median_buf_size = mc.get("median_buffer_size", 5)

    tid = turbine_id
    if tid not in _ferrous_windows:
        _ferrous_windows[tid] = deque(maxlen=window_size)
        _acid_windows[tid] = deque(maxlen=window_size)
        _median_buffers_ferrous[tid] = deque(maxlen=median_buf_size)
        _median_buffers_acid[tid] = deque(maxlen=median_buf_size)

    filtered_ferrous = _sigma_filter(ferromagnetic_particles, _ferrous_windows[tid], sigma_threshold)
    filtered_acid = _sigma_filter(acid_value, _acid_windows[tid], sigma_threshold)

    filtered_ferrous = _median_filter(filtered_ferrous, _median_buffers_ferrous[tid])
    filtered_acid = _median_filter(filtered_acid, _median_buffers_acid[tid])

    _ferrous_windows[tid].append(filtered_ferrous)
    _acid_windows[tid].append(filtered_acid)

    ferrous_rate = _calculate_weighted_rate(list(_ferrous_windows[tid]))
    acid_rate = _calculate_weighted_rate(list(_acid_windows[tid]))

    ferrous_score = max(0, 100 - ferrous_rate * ferrous_coeff)
    acid_score = max(0, 100 - acid_rate * acid_coeff)

    ferrous_contrib = ferrous_score * weight_ferrous
    acid_contrib = acid_score * weight_acid
    total_score = ferrous_contrib + acid_contrib

    influx_service.write_health_score(tid, total_score, ferrous_contrib, acid_contrib)

    return {
        "turbine_id": tid,
        "score": round(total_score, 2),
        "ferromagnetic_contribution": round(ferrous_contrib, 2),
        "acid_contribution": round(acid_contrib, 2),
        "model": config.get_turbine_model(tid),
    }


def _calculate_weighted_rate(window: list) -> float:
    if len(window) < 2:
        return 0.0
    rates = []
    n = len(window)
    for i in range(1, n):
        rate = window[i] - window[i - 1]
        rates.append(rate)
    if not rates:
        return 0.0
    weighted_sum = 0.0
    weight_total = 0.0
    for i, rate in enumerate(rates):
        weight = i + 1
        weighted_sum += rate * weight
        weight_total += weight
    return weighted_sum / weight_total if weight_total > 0 else 0.0


def get_health_status(score: float) -> str:
    if score > 80:
        return "healthy"
    elif score >= 50:
        return "warning"
    else:
        return "critical"


def get_health_color(score: float) -> str:
    if score > 80:
        return "#22c55e"
    elif score >= 50:
        return "#eab308"
    else:
        return "#ef4444"


SPARE_PARTS_MAP = {
    "ferromagnetic_particles": [
        "齿轮箱滤芯 GL-200",
        "磁性塞 M-16",
        "齿轮油 ISO VG 320 200L",
        "轴承组件 ZWZ-23156",
    ],
    "acid_value": [
        "齿轮油 ISO VG 320 200L",
        "油液再生滤芯 RX-100",
        "冷却器密封垫 PK-50",
        "油泵总成 OP-320",
    ],
    "moisture_content": [
        "真空脱水器滤芯 VC-80",
        "呼吸器干燥剂 DB-5",
        "齿轮油 ISO VG 320 200L",
        "冷却器芯体 CC-200",
    ],
    "general": [
        "齿轮油 ISO VG 320 200L",
        "齿轮箱滤芯 GL-200",
        "轴承组件 ZWZ-23156",
        "密封件套装 SK-80",
    ],
}


def recommend_spare_parts(turbine_id: str, sensor_data: dict) -> list:
    thresholds = config.get_sensor_thresholds(turbine_id)
    parts = set()
    if sensor_data.get("ferromagnetic_particles", 0) > thresholds.get("ferromagnetic_particles", {}).get("warning", 50):
        parts.update(SPARE_PARTS_MAP["ferromagnetic_particles"])
    if sensor_data.get("acid_value", 0) > thresholds.get("acid_value", {}).get("warning", 1.5):
        parts.update(SPARE_PARTS_MAP["acid_value"])
    if sensor_data.get("moisture_content", 0) > thresholds.get("moisture_content", {}).get("warning", 300):
        parts.update(SPARE_PARTS_MAP["moisture_content"])
    if not parts:
        parts.update(SPARE_PARTS_MAP["general"])
    return list(parts)


async def _redis_listener():
    global _pubsub
    channel = config.REDIS_CH_SENSOR()
    await _pubsub.subscribe(channel)
    print(f"[health_evaluator] Subscribed to Redis channel: {channel}")
    try:
        async for message in _pubsub.listen():
            if message["type"] == "message":
                try:
                    reading = json.loads(message["data"])
                    turbine_id = reading.get("turbine_id", "")
                    ferrous = reading.get("ferromagnetic_particles", 0)
                    acid = reading.get("acid_value", 0)

                    result = calculate_health_score(turbine_id, ferrous, acid)

                    health_channel = config.REDIS_CH_HEALTH()
                    await _redis_client.publish(health_channel, json.dumps({
                        "type": "health_score",
                        "data": result,
                        "sensor_reading": reading,
                    }))
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    print(f"[health_evaluator] Processing error: {e}")
    except asyncio.CancelledError:
        pass
    finally:
        await _pubsub.unsubscribe(channel)


async def start(loop: asyncio.AbstractEventLoop):
    global _redis_client, _pubsub, _task
    _redis_client = aioredis.from_url(config.REDIS_URL(), decode_responses=True)
    _pubsub = _redis_client.pubsub()
    _task = loop.create_task(_redis_listener())
    print("[health_evaluator] Started")


async def stop():
    global _redis_client, _pubsub, _task
    if _task:
        _task.cancel()
        try:
            await _task
        except asyncio.CancelledError:
            pass
    if _pubsub:
        await _pubsub.close()
    if _redis_client:
        await _redis_client.close()
        _redis_client = None
    print("[health_evaluator] Stopped")
