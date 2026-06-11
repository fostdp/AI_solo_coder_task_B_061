import yaml
import os
from typing import Optional

_CONFIG = None

_CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "health_config.yaml")


def _load_yaml() -> dict:
    with open(_CONFIG_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def get_config() -> dict:
    global _CONFIG
    if _CONFIG is None:
        _CONFIG = _load_yaml()
    return _CONFIG


def reload_config():
    global _CONFIG
    _CONFIG = _load_yaml()
    return _CONFIG


def get_turbine_model(turbine_id: str) -> str:
    cfg = get_config()
    mapping = cfg.get("turbine_model_mapping", {})
    return mapping.get(turbine_id, "default")


def get_model_config(turbine_id: str) -> dict:
    cfg = get_config()
    model_name = get_turbine_model(turbine_id)
    models = cfg.get("turbine_models", {})
    return models.get(model_name, models.get("default", {}))


def get_sensor_thresholds(turbine_id: str) -> dict:
    mc = get_model_config(turbine_id)
    return mc.get("sensor_thresholds", {})


INFLUX_URL = property(lambda self: get_config()["influxdb"]["url"])
INFLUX_TOKEN = property(lambda self: get_config()["influxdb"]["token"])
INFLUX_ORG = property(lambda self: get_config()["influxdb"]["org"])


def _g(key: str, default=None):
    cfg = get_config()
    keys = key.split(".")
    val = cfg
    for k in keys:
        if isinstance(val, dict):
            val = val.get(k)
        else:
            return default
        if val is None:
            return default
    return val


INFLUX_URL = lambda: os.environ.get("INFLUXDB_URL", _g("influxdb.url", "http://localhost:8086"))
INFLUX_TOKEN = lambda: os.environ.get("INFLUXDB_TOKEN", _g("influxdb.token", ""))
INFLUX_ORG = lambda: os.environ.get("INFLUXDB_ORG", _g("influxdb.org", "wind-farm"))
INFLUX_BUCKET_SENSOR = lambda: _g("influxdb.buckets.sensor", "sensor_data")
INFLUX_BUCKET_ALERTS = lambda: _g("influxdb.buckets.alerts", "alerts")
INFLUX_BUCKET_HEALTH = lambda: _g("influxdb.buckets.health", "health_scores")
INFLUX_BUCKET_WORKORDERS = lambda: _g("influxdb.buckets.workorders", "work_orders")
INFLUX_BUCKET_VIBRATION = lambda: _g("influxdb.buckets.vibration", "vibration_data")
INFLUX_BUCKET_LIFE_PREDICTION = lambda: _g("influxdb.buckets.life_prediction", "life_predictions")
INFLUX_BUCKET_PURCHASE_REQUESTS = lambda: _g("influxdb.buckets.purchase_requests", "purchase_requests")

MQTT_BROKER = lambda: os.environ.get("MQTT_HOST", _g("mqtt.broker", "localhost"))
MQTT_PORT = lambda: int(os.environ.get("MQTT_PORT", _g("mqtt.port", 1883)))
MQTT_TOPIC = lambda: _g("mqtt.topic", "windfarm/+/gearbox/+")
MQTT_VIBRATION_TOPIC = lambda: _g("mqtt.vibration_topic", "windfarm/+/vibration/+")

ALERT_LEVEL_1_DURATION = lambda: _g("alert.level1_duration", 600)
ALERT_LEVEL_2_THRESHOLD = lambda: _g("alert.level2_threshold", 60.0)
ALERT_LEVEL_3_MOISTURE_PPM = lambda: _g("alert.level3_moisture_ppm", 500.0)

REDIS_URL = lambda: os.environ.get("REDIS_URL", _g("redis.url", "redis://localhost:6379/0"))
REDIS_CH_SENSOR = lambda: _g("redis.channels.sensor_data", "wind:sensor_data")
REDIS_CH_HEALTH = lambda: _g("redis.channels.health_events", "wind:health_events")
REDIS_CH_ALERT = lambda: _g("redis.channels.alert_events", "wind:alert_events")
REDIS_CH_VIBRATION = lambda: _g("redis.channels.vibration_data", "wind:vibration_data")

SMTP_HOST = lambda: _g("smtp.host", "smtp.example.com")
SMTP_PORT = lambda: _g("smtp.port", 587)
SMTP_USER = lambda: _g("smtp.user", "")
SMTP_PASSWORD = lambda: _g("smtp.password", "")
SMTP_FROM = lambda: _g("smtp.from", "")
SMTP_TO = lambda: _g("smtp.to", [])

NUM_TURBINES = lambda: _g("num_turbines", 80)

VIBRATION_SAMPLING_RATE = lambda: _g("vibration.sampling_rate", 10240)
VIBRATION_FFT_SIZE = lambda: _g("vibration.fft_size", 2048)
VIBRATION_GEAR_MESH_FREQ = lambda: _g("vibration.gear_mesh_freq_hz", 320.0)
VIBRATION_BEARING_BPFO = lambda: _g("vibration.bearing_bpfo_hz", 89.5)
VIBRATION_BEARING_BPFI = lambda: _g("vibration.bearing_bpfi_hz", 130.5)
VIBRATION_BEARING_BSF = lambda: _g("vibration.bearing_bsf_hz", 58.2)
VIBRATION_BEARING_FTF = lambda: _g("vibration.bearing_ftf_hz", 11.3)
VIBRATION_RMS_WARNING = lambda: _g("vibration.vibration_rms_warning", 5.0)
VIBRATION_RMS_CRITICAL = lambda: _g("vibration.vibration_rms_critical", 10.0)
VIBRATION_FAULT_AMPLITUDE_THRESHOLD = lambda: _g("vibration.fault_amplitude_threshold", 0.3)

LIFE_PREDICTION_MIN_POINTS = lambda: _g("life_prediction.min_data_points", 10)
LIFE_PREDICTION_VISCOSITY_CRITICAL = lambda: _g("life_prediction.viscosity_critical_low", 240.0)
LIFE_PREDICTION_ACID_CRITICAL = lambda: _g("life_prediction.acid_critical_high", 2.5)
LIFE_PREDICTION_HORIZON = lambda: _g("life_prediction.prediction_horizon_days", 180)
LIFE_PREDICTION_CONFIDENCE = lambda: _g("life_prediction.confidence_threshold", 0.7)

ERP_ENABLED = lambda: _g("erp.inventory_check_enabled", True)
ERP_PURCHASE_ENABLED = lambda: _g("erp.purchase_request_enabled", True)
ERP_DELIVERY_MIN = lambda: _g("erp.simulated_delivery_days_min", 3)
ERP_DELIVERY_MAX = lambda: _g("erp.simulated_delivery_days_max", 14)


def get_vibration_model_config(turbine_id: str) -> dict:
    model_name = get_turbine_model(turbine_id)
    cfg = get_config()
    models = cfg.get("vibration", {}).get("models", {})
    return models.get(model_name, {})


def get_turbine_metadata(turbine_id: str) -> dict:
    cfg = get_config()
    metadata = cfg.get("turbine_metadata", {})
    return metadata.get(turbine_id, {"install_year": 2020, "operating_hours": 20000})
