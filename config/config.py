import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    INFLUXDB_URL = os.getenv("INFLUXDB_URL", "http://localhost:8086")
    INFLUXDB_TOKEN = os.getenv("INFLUXDB_TOKEN", "your-token-here")
    INFLUXDB_ORG = os.getenv("INFLUXDB_ORG", "wind-farm")
    INFLUXDB_BUCKET = os.getenv("INFLUXDB_BUCKET", "gearbox-data")
    
    MQTT_BROKER = os.getenv("MQTT_BROKER", "localhost")
    MQTT_PORT = int(os.getenv("MQTT_PORT", 1883))
    MQTT_TOPIC = os.getenv("MQTT_TOPIC", "windfarm/gearbox/#")
    
    SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
    SMTP_PORT = int(os.getenv("SMTP_PORT", 587))
    SMTP_USER = os.getenv("SMTP_USER", "your-email@gmail.com")
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "your-app-password")
    ALERT_EMAIL_RECIPIENTS = os.getenv("ALERT_EMAIL_RECIPIENTS", "ops@windfarm.com").split(",")
    
    FAN_COUNT = 80
    SENSOR_COUNT = 10
    REPORT_INTERVAL = 30
    
    THRESHOLDS = {
        "temperature": {"warning": 75, "critical": 85, "unit": "°C"},
        "moisture": {"warning": 300, "critical": 500, "unit": "ppm"},
        "ferrous_particles": {"warning": 50, "critical": 100, "unit": "ppm"},
        "viscosity": {"warning": 350, "critical": 400, "unit": "cSt"},
        "acid_value": {"warning": 1.5, "critical": 2.0, "unit": "mgKOH/g"}
    }
    
    HEALTH_WEIGHTS = {
        "ferrous_particles": 0.6,
        "acid_value": 0.4
    }
    
    WINDOW_SIZE = 24 * 60 * 2
