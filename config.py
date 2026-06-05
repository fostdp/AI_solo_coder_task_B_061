INFLUX_URL = "http://localhost:8086"
INFLUX_TOKEN = "wind-monitor-admin-token"
INFLUX_ORG = "wind-farm"
INFLUX_BUCKET_SENSOR = "sensor_data"
INFLUX_BUCKET_ALERTS = "alerts"
INFLUX_BUCKET_HEALTH = "health_scores"
INFLUX_BUCKET_WORKORDERS = "work_orders"

MQTT_BROKER = "localhost"
MQTT_PORT = 1883
MQTT_TOPIC = "windfarm/+/gearbox/+"

ALERT_LEVEL_1_DURATION = 600
ALERT_LEVEL_2_THRESHOLD = 60.0
ALERT_LEVEL_3_MOISTURE_PPM = 500.0

HEALTH_WINDOW_SIZE = 20
HEALTH_WEIGHT_FERROUS = 0.6
HEALTH_WEIGHT_ACID = 0.4

SENSOR_THRESHOLDS = {
    "oil_temperature": {"warning": 75.0, "critical": 90.0},
    "moisture_content": {"warning": 300.0, "critical": 500.0},
    "ferromagnetic_particles": {"warning": 50.0, "critical": 100.0},
    "viscosity": {"warning": 320.0, "critical": 400.0},
    "acid_value": {"warning": 1.5, "critical": 2.5},
}

SMTP_HOST = "smtp.example.com"
SMTP_PORT = 587
SMTP_USER = "alerts@windfarm.com"
SMTP_PASSWORD = "password"
SMTP_FROM = "alerts@windfarm.com"
SMTP_TO = ["ops@windfarm.com"]

NUM_TURBINES = 80
