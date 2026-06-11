import json
import asyncio
import paho.mqtt.client as mqtt
import redis.asyncio as aioredis
import config

_mqtt_client = None
_group_queues: list[asyncio.Queue] = []
_group_tasks: list[asyncio.Task] = []
_vibration_queues: list[asyncio.Queue] = []
_vibration_tasks: list[asyncio.Task] = []
_redis_client: aioredis.Redis = None
_loop = None


def _turbine_to_group(turbine_id: str) -> int:
    try:
        num = int(turbine_id.lstrip("T"))
        num_groups = config._g("mqtt.num_groups", 8)
        turbines_per_group = config._g("mqtt.turbines_per_group", 10)
        return (num - 1) // turbines_per_group
    except (ValueError, IndexError):
        return 0


def _on_connect(client, userdata, flags, rc):
    print(f"[mqtt_gateway] MQTT connected with result code {rc}")
    topic = config.MQTT_TOPIC()
    client.subscribe(topic)
    print(f"[mqtt_gateway] Subscribed to {topic}")
    vib_topic = config.MQTT_VIBRATION_TOPIC()
    client.subscribe(vib_topic)
    print(f"[mqtt_gateway] Subscribed to {vib_topic}")


def _on_message(client, userdata, msg):
    try:
        payload = json.loads(msg.payload.decode("utf-8"))
        parts = msg.topic.split("/")
        is_vibration = len(parts) >= 3 and parts[2] == "vibration"
        if len(parts) >= 4:
            payload["turbine_id"] = parts[1]
            payload["sensor_id"] = parts[3]
        group_idx = _turbine_to_group(payload.get("turbine_id", "T001"))
        if _loop is not None:
            if is_vibration:
                _loop.call_soon_threadsafe(_vibration_queues[group_idx].put_nowait, payload)
            else:
                _loop.call_soon_threadsafe(_group_queues[group_idx].put_nowait, payload)
    except asyncio.QueueFull:
        pass
    except Exception as e:
        print(f"[mqtt_gateway] Message dispatch error: {e}")


def _on_disconnect(client, userdata, rc):
    print(f"[mqtt_gateway] MQTT disconnected with result code {rc}")


async def _group_consumer(queue: asyncio.Queue, group_idx: int):
    while True:
        try:
            reading = await queue.get()
            await _process_and_publish(reading)
            queue.task_done()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[mqtt_gateway] Group {group_idx} consumer error: {e}")


async def _process_and_publish(reading: dict):
    import influx_service
    influx_service.write_sensor_data(reading)

    if _redis_client is not None:
        channel = config.REDIS_CH_SENSOR()
        await _redis_client.publish(channel, json.dumps(reading))


async def _vibration_consumer(queue: asyncio.Queue, group_idx: int):
    while True:
        try:
            reading = await queue.get()
            await _process_vibration(reading)
            queue.task_done()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f"[mqtt_gateway] Vibration group {group_idx} consumer error: {e}")


async def _process_vibration(reading: dict):
    import influx_service
    influx_service.write_vibration_data(reading)

    if _redis_client is not None:
        channel = config.REDIS_CH_VIBRATION()
        await _redis_client.publish(channel, json.dumps(reading))


async def start(loop: asyncio.AbstractEventLoop):
    global _mqtt_client, _group_queues, _group_tasks, _vibration_queues, _vibration_tasks, _redis_client, _loop
    _loop = loop

    _redis_client = aioredis.from_url(config.REDIS_URL(), decode_responses=True)
    print("[mqtt_gateway] Redis client connected")

    num_groups = config._g("mqtt.num_groups", 8)
    for i in range(num_groups):
        q_size = config._g("mqtt.group_queue_size", 500)
        q = asyncio.Queue(maxsize=q_size)
        _group_queues.append(q)
        task = loop.create_task(_group_consumer(q, i))
        _group_tasks.append(task)

        vq = asyncio.Queue(maxsize=q_size)
        _vibration_queues.append(vq)
        vtask = loop.create_task(_vibration_consumer(vq, i))
        _vibration_tasks.append(vtask)
    print(f"[mqtt_gateway] Created {num_groups} consumer groups (oil + vibration)")

    _mqtt_client = mqtt.Client(client_id="wind-mqtt-gateway", protocol=mqtt.MQTTv311)
    _mqtt_client.on_connect = _on_connect
    _mqtt_client.on_message = _on_message
    _mqtt_client.on_disconnect = _on_disconnect

    try:
        _mqtt_client.connect(config.MQTT_BROKER(), config.MQTT_PORT(), 60)
        _mqtt_client.loop_start()
        print("[mqtt_gateway] MQTT client started")
    except Exception as e:
        print(f"[mqtt_gateway] MQTT connection failed: {e}")


async def stop():
    global _mqtt_client, _group_queues, _group_tasks, _vibration_queues, _vibration_tasks, _redis_client
    if _mqtt_client:
        _mqtt_client.loop_stop()
        _mqtt_client.disconnect()
        print("[mqtt_gateway] MQTT client stopped")
    for task in _group_tasks + _vibration_tasks:
        task.cancel()
    _group_tasks.clear()
    _group_queues.clear()
    _vibration_tasks.clear()
    _vibration_queues.clear()
    if _redis_client:
        await _redis_client.close()
        _redis_client = None
        print("[mqtt_gateway] Redis client closed")
