import json
import asyncio
import paho.mqtt.client as mqtt
import config
import alert_service

_mqtt_client = None


def get_mqtt_client():
    return _mqtt_client


def on_connect(client, userdata, flags, rc):
    print(f"MQTT connected with result code {rc}")
    client.subscribe(config.MQTT_TOPIC)
    print(f"Subscribed to {config.MQTT_TOPIC}")


def on_message(client, userdata, msg):
    try:
        payload = json.loads(msg.payload.decode("utf-8"))
        parts = msg.topic.split("/")
        if len(parts) >= 4:
            payload["turbine_id"] = parts[1]
            payload["sensor_id"] = parts[3]
        asyncio.get_event_loop().create_task(alert_service.process_reading(payload))
    except Exception as e:
        print(f"MQTT message processing error: {e}")


def on_disconnect(client, userdata, rc):
    print(f"MQTT disconnected with result code {rc}")


def start_mqtt(loop=None):
    global _mqtt_client
    _mqtt_client = mqtt.Client(client_id="wind-monitor-backend", protocol=mqtt.MQTTv311)
    _mqtt_client.on_connect = on_connect
    _mqtt_client.on_message = on_message
    _mqtt_client.on_disconnect = on_disconnect

    try:
        _mqtt_client.connect(config.MQTT_BROKER, config.MQTT_PORT, 60)
        _mqtt_client.loop_start()
        print("MQTT client started")
    except Exception as e:
        print(f"MQTT connection failed: {e}")


def stop_mqtt():
    global _mqtt_client
    if _mqtt_client:
        _mqtt_client.loop_stop()
        _mqtt_client.disconnect()
        print("MQTT client stopped")
