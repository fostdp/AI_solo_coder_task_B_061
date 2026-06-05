from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from influxdb_client import InfluxDBClient, Point
from influxdb_client.client.write_api import SYNCHRONOUS
import redis
import json
from datetime import datetime
from typing import Dict, List
import threading
import asyncio
import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config.config import Config
from models import GearboxData

app = FastAPI(title="风力发电机齿轮箱润滑油在线监测系统")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

influx_client = InfluxDBClient(
    url=Config.INFLUXDB_URL,
    token=Config.INFLUXDB_TOKEN,
    org=Config.INFLUXDB_ORG
)
write_api = influx_client.write_api(write_options=SYNCHRONOUS)
query_api = influx_client.query_api()

redis_client = redis.Redis(
    host=os.getenv("REDIS_HOST", "localhost"),
    port=int(os.getenv("REDIS_PORT", 6379)),
    decode_responses=True
)

REDIS_CHANNEL_DATA = "windfarm:raw_data"
REDIS_CHANNEL_HEALTH = "windfarm:health_score"
REDIS_CHANNEL_ALERT = "windfarm:alert"

active_connections: List[WebSocket] = []
fan_latest_data: Dict[str, Dict] = {}
fan_health_scores: Dict[str, float] = {}

data_lock = threading.Lock()

class InfluxDBWriter:
    def __init__(self):
        self.is_running = False
        self.thread = None
    
    def start(self):
        self.is_running = True
        self.thread = threading.Thread(target=self._listen, daemon=True)
        self.thread.start()
        print("InfluxDB Writer 已启动")
    
    def _listen(self):
        pubsub = redis_client.pubsub()
        pubsub.subscribe(REDIS_CHANNEL_DATA)
        
        for message in pubsub.listen():
            if not self.is_running:
                break
            
            if message["type"] == "message":
                try:
                    data = json.loads(message["data"])
                    self._write_to_influx(data)
                except Exception as e:
                    print(f"写入InfluxDB失败: {e}")
        
        pubsub.close()
    
    def _write_to_influx(self, data: Dict):
        fan_id = data["fan_id"]
        timestamp = datetime.fromisoformat(data["timestamp"])
        sensors = data["sensors"]
        
        points = []
        for sensor_id, sensor_data in sensors.items():
            point = Point("gearbox_oil") \
                .tag("fan_id", fan_id) \
                .tag("sensor_id", sensor_id)
            
            for param, value in sensor_data.items():
                if isinstance(value, (int, float)):
                    point = point.field(param, value)
            
            point = point.time(timestamp)
            points.append(point)
        
        if points:
            write_api.write(bucket=Config.INFLUXDB_BUCKET, record=points)
        
        with data_lock:
            avg_data = self._average_sensors(sensors)
            fan_latest_data[fan_id] = avg_data
    
    def _average_sensors(self, sensors_data: Dict) -> Dict:
        params = ["temperature", "moisture", "ferrous_particles", "viscosity", "acid_value"]
        avg_values = {}
        
        for param in params:
            values = []
            for sensor_data in sensors_data.values():
                if isinstance(sensor_data, dict):
                    values.append(sensor_data.get(param, 0))
            avg_values[param] = sum(values) / len(values) if values else 0
        
        return avg_values
    
    def stop(self):
        self.is_running = False

influx_writer = InfluxDBWriter()

class HealthScoreSubscriber:
    def __init__(self):
        self.is_running = False
        self.thread = None
    
    def start(self):
        self.is_running = True
        self.thread = threading.Thread(target=self._listen, daemon=True)
        self.thread.start()
        print("Health Score Subscriber 已启动")
    
    def _listen(self):
        pubsub = redis_client.pubsub()
        pubsub.subscribe(REDIS_CHANNEL_HEALTH)
        
        for message in pubsub.listen():
            if not self.is_running:
                break
            
            if message["type"] == "message":
                try:
                    data = json.loads(message["data"])
                    self._update_health_score(data)
                except Exception as e:
                    print(f"更新健康评分失败: {e}")
        
        pubsub.close()
    
    def _update_health_score(self, data: Dict):
        fan_id = data["fan_id"]
        health_score = data["health_score"]
        
        with data_lock:
            fan_health_scores[fan_id] = health_score
        
        asyncio.run_coroutine_threadsafe(
            broadcast_fan_update(fan_id, data.get("current_data", {})),
            asyncio.get_event_loop_policy().get_event_loop()
        )
    
    def stop(self):
        self.is_running = False

health_subscriber = HealthScoreSubscriber()

class AlertSubscriber:
    def __init__(self):
        self.is_running = False
        self.thread = None
    
    def start(self):
        self.is_running = True
        self.thread = threading.Thread(target=self._listen, daemon=True)
        self.thread.start()
        print("Alert Subscriber 已启动")
    
    def _listen(self):
        pubsub = redis_client.pubsub()
        pubsub.subscribe(REDIS_CHANNEL_ALERT)
        
        for message in pubsub.listen():
            if not self.is_running:
                break
            
            if message["type"] == "message":
                try:
                    alert = json.loads(message["data"])
                    asyncio.run_coroutine_threadsafe(
                        broadcast_alert(alert),
                        asyncio.get_event_loop_policy().get_event_loop()
                    )
                except Exception as e:
                    print(f"推送告警失败: {e}")
        
        pubsub.close()
    
    def stop(self):
        self.is_running = False

alert_subscriber = AlertSubscriber()

async def broadcast_alert(alert: Dict):
    for connection in active_connections:
        try:
            await connection.send_json({"type": "alert", "data": alert})
        except:
            pass

async def broadcast_fan_update(fan_id: str, data: Dict):
    for connection in active_connections:
        try:
            await connection.send_json({
                "type": "fan_update",
                "data": {
                    "fan_id": fan_id,
                    "health_score": fan_health_scores.get(fan_id, 100),
                    "data": data
                }
            })
        except:
            pass

@app.on_event("startup")
async def startup_event():
    print("系统启动中...")
    influx_writer.start()
    health_subscriber.start()
    alert_subscriber.start()

@app.on_event("shutdown")
async def shutdown_event():
    print("系统关闭中...")
    influx_writer.stop()
    health_subscriber.stop()
    alert_subscriber.stop()
    influx_client.close()
    redis_client.close()

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    active_connections.append(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            await websocket.send_json({"type": "pong", "message": "received"})
    except WebSocketDisconnect:
        active_connections.remove(websocket)

@app.get("/api/fans")
async def get_all_fans():
    fans = []
    with data_lock:
        for i in range(1, Config.FAN_COUNT + 1):
            fan_id = f"FAN-{i:03d}"
            health_score = fan_health_scores.get(fan_id, 95.0)
            health_level = "healthy" if health_score > 80 else "warning" if health_score >= 50 else "critical"
            
            fans.append({
                "fan_id": fan_id,
                "health_score": health_score,
                "health_level": health_level,
                "data": fan_latest_data.get(fan_id, {}),
                "position": {
                    "row": (i - 1) // 10,
                    "col": (i - 1) % 10
                }
            })
    return fans

@app.get("/api/fans/{fan_id}")
async def get_fan_detail(fan_id: str):
    query = f'''
    from(bucket: "{Config.INFLUXDB_BUCKET}")
        |> range(start: -7d)
        |> filter(fn: (r) => r["_measurement"] == "gearbox_oil")
        |> filter(fn: (r) => r["fan_id"] == "{fan_id}")
        |> filter(fn: (r) => r["sensor_id"] == "sensor_01")
        |> aggregateWindow(every: 1h, fn: mean, createEmpty: false)
        |> yield(name: "mean")
    '''
    
    try:
        result = query_api.query(query)
        trend_data = {}
        params = ["temperature", "moisture", "ferrous_particles", "viscosity", "acid_value"]
        
        for param in params:
            trend_data[param] = []
        
        for table in result:
            for record in table.records:
                param = record.get_field()
                if param in params:
                    trend_data[param].append({
                        "time": record.get_time().isoformat(),
                        "value": record.get_value()
                    })
        
        with data_lock:
            health_score = fan_health_scores.get(fan_id, 95.0)
            current_data = fan_latest_data.get(fan_id, {})
        
        return {
            "fan_id": fan_id,
            "health_score": health_score,
            "trend_data": trend_data,
            "health_history": [],
            "current_data": current_data
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/alerts")
async def get_alerts(active: bool = True):
    return []

@app.post("/api/alerts/{alert_id}/acknowledge")
async def acknowledge_alert(alert_id: str):
    return {"success": True, "message": "告警已确认"}

@app.get("/api/maintenance")
async def get_maintenance_orders():
    return []

@app.post("/api/maintenance/{order_id}/complete")
async def complete_maintenance(order_id: str):
    return {"success": True, "message": "工单已完成"}

@app.get("/api/health")
async def system_health():
    with data_lock:
        return {
            "status": "running",
            "timestamp": datetime.now().isoformat(),
            "fans_monitored": len(fan_health_scores),
            "active_connections": len(active_connections)
        }

@app.post("/api/data")
async def receive_data(data: GearboxData):
    try:
        payload = {
            "fan_id": data.fan_id,
            "timestamp": data.timestamp,
            "sensors": {k: v.dict() for k, v in data.sensors.items()}
        }
        
        redis_client.publish(REDIS_CHANNEL_DATA, json.dumps(payload, ensure_ascii=False))
        
        return {"success": True}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
