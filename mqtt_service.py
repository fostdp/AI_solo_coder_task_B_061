import json
import asyncio
import paho.mqtt.client as mqtt
import config
import alert_service

_mqtt_client = None
_group_queues: list[asyncio.Queue] = []
_group_tasks: list[asyncio.Task] = []
NUM_GROUPS = 8
TURBINES_PER_GROUP = 10


def _turbine_to_group(turbine_id: str) -> int:
    try:
        num = int(turbine_id.lstrip("T"))
        return (num - 1) // TURBINES_PER_GROUP
    except (ValueError, IndexError):
        return 0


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
        group_idx = _turbine_to_group(payload.get("turbine_id", "T001"))
        try:
            _group_queues[group_idx].put_nowait(payload)
        except asyncio.QueueFull:
            print(f"Group {group_idx} queue full, dropping message for {payload.get('turbine_id')}")
    except Exception as e:
        print(f"MQTT message dispatch error: {e}")


def on_disconnect(client, userdata, rc):
    print(f"MQTT disconnected with result code {rc}")


async def _group_consumer(queue: asyncio.Queue, group_idx: int):
    while True:
        try:
            reading = await queue.get()
            await alert_service.process_reading(reading)
            queue.task_done()
        except Exception as e:
            print(f"Group {group_idx} consumer error: {e}")


def start_mqtt(loop=None):
    global _mqtt_client, _group_queues, _group_tasks

    for i in range(NUM_GROUPS):
        q = asyncio.Queue(maxsize=500)
        _group_queues.append(q)
        task = loop.create_task(_group_consumer(q, i))
        _group_tasks.append(task)
    print(f"Created {NUM_GROUPS} consumer groups, {TURBINES_PER_GROUP} turbines each")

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
    global _mqtt_client, _group_queues, _group_tasks
    if _mqtt_client:
        _mqtt_client.loop_stop()
        _mqtt_client.disconnect()
        print("MQTT client stopped")
    for task in _group_tasks:
        task.cancel()
    _group_tasks.clear()
    _group_queues.clear()
