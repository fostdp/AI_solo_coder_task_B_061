from collections import defaultdict, deque
from datetime import datetime
import statistics
import config
import influx_service

_ferrous_windows: dict[str, deque] = defaultdict(lambda: deque(maxlen=config.HEALTH_WINDOW_SIZE))
_acid_windows: dict[str, deque] = defaultdict(lambda: deque(maxlen=config.HEALTH_WINDOW_SIZE))
_health_history: dict[str, deque] = defaultdict(lambda: deque(maxlen=5))

_median_buffers_ferrous: dict[str, deque] = defaultdict(lambda: deque(maxlen=5))
_median_buffers_acid: dict[str, deque] = defaultdict(lambda: deque(maxlen=5))


def _sigma_filter(turbine_id: str, raw_value: float, window: deque) -> float:
    if len(window) < 5:
        return raw_value
    values = list(window)
    mean = statistics.mean(values)
    stdev = statistics.stdev(values)
    if stdev == 0:
        return raw_value
    z_score = abs(raw_value - mean) / stdev
    if z_score > 3.0:
        return mean
    return raw_value


def _median_filter(value: float, buffer: deque) -> float:
    buffer.append(value)
    if len(buffer) < 3:
        return value
    return statistics.median(buffer)


def calculate_health_score(turbine_id: str, ferromagnetic_particles: float, acid_value: float) -> dict:
    filtered_ferrous = _sigma_filter(turbine_id, ferromagnetic_particles, _ferrous_windows[turbine_id])
    filtered_acid = _sigma_filter(turbine_id, acid_value, _acid_windows[turbine_id])

    filtered_ferrous = _median_filter(filtered_ferrous, _median_buffers_ferrous[turbine_id])
    filtered_acid = _median_filter(filtered_acid, _median_buffers_acid[turbine_id])

    _ferrous_windows[turbine_id].append(filtered_ferrous)
    _acid_windows[turbine_id].append(filtered_acid)

    ferrous_window = list(_ferrous_windows[turbine_id])
    acid_window = list(_acid_windows[turbine_id])

    ferrous_rate = _calculate_weighted_rate(ferrous_window)
    acid_rate = _calculate_weighted_rate(acid_window)

    ferrous_score = max(0, 100 - ferrous_rate * 10)
    acid_score = max(0, 100 - acid_rate * 40)

    ferrous_contrib = ferrous_score * config.HEALTH_WEIGHT_FERROUS
    acid_contrib = acid_score * config.HEALTH_WEIGHT_ACID
    total_score = ferrous_contrib + acid_contrib

    _health_history[turbine_id].append(total_score)

    influx_service.write_health_score(turbine_id, total_score, ferrous_contrib, acid_contrib)

    return {
        "turbine_id": turbine_id,
        "score": round(total_score, 2),
        "ferromagnetic_contribution": round(ferrous_contrib, 2),
        "acid_contribution": round(acid_contrib, 2),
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
    parts = set()
    if sensor_data.get("ferromagnetic_particles", 0) > config.SENSOR_THRESHOLDS["ferromagnetic_particles"]["warning"]:
        parts.update(SPARE_PARTS_MAP["ferromagnetic_particles"])
    if sensor_data.get("acid_value", 0) > config.SENSOR_THRESHOLDS["acid_value"]["warning"]:
        parts.update(SPARE_PARTS_MAP["acid_value"])
    if sensor_data.get("moisture_content", 0) > config.SENSOR_THRESHOLDS["moisture_content"]["warning"]:
        parts.update(SPARE_PARTS_MAP["moisture_content"])
    if not parts:
        parts.update(SPARE_PARTS_MAP["general"])
    return list(parts)
