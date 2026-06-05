import paho.mqtt.client as mqtt
import json
import threading
import queue
import redis
from datetime import datetime
from typing import Dict, List
import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config.config import Config

GROUP_COUNT = 8
FANS_PER_GROUP = 10

REDIS_CHANNEL_DATA = "windfarm:raw_data"
REDIS_CHANNEL_HEALTH = "windfarm:health_score"
REDIS_CHANNEL_ALERT = "windfarm:alert"

class FanMessageGroup:
    def __init__(self, group_id: int, redis_client: redis.Redis):
        self.group_id = group_id
        self.message_queue: queue.Queue = queue.Queue(maxsize=1000)
        self.is_running = False
        self.thread = None
        self.redis = redis_client
    
    def start(self):
        self.is_running = True
        self.thread = threading.Thread(target=self._process_loop, daemon=True)
        self.thread.start()
        print(f"消费者组 {self.group_id} 已启动")
    
    def stop(self):
        self.is_running = False
        if self.thread:
            self.thread.join(timeout=2)
    
    def add_message(self, payload: Dict):
        try:
            self.message_queue.put_nowait(payload)
        except queue.Full:
            print(f"消费者组 {self.group_id} 队列已满，丢弃消息")
    
    def _process_loop(self):
        while self.is_running:
            try:
                payload = self.message_queue.get(timeout=1)
                self._process_message(payload)
                self.message_queue.task_done()
            except queue.Empty:
                continue
            except Exception as e:
                print(f"消费者组 {self.group_id} 处理异常: {e}")
    
    def _process_message(self, payload: Dict):
        try:
            fan_id = payload["fan_id"]
            timestamp = payload["timestamp"]
            sensors = payload["sensors"]
            
            message = {
                "fan_id": fan_id,
                "timestamp": timestamp,
                "sensors": sensors,
                "received_at": datetime.now().isoformat()
            }
            
            self.redis.publish(REDIS_CHANNEL_DATA, json.dumps(message, ensure_ascii=False))
            
        except Exception as e:
            print(f"消费者组 {self.group_id} 发布Redis消息失败: {e}")

class MQTTGateway:
    def __init__(self):
        self.client = mqtt.Client(client_id="windfarm_gateway")
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message
        self.message_groups: List[FanMessageGroup] = []
        
        self.redis = redis.Redis(
            host=os.getenv("REDIS_HOST", "localhost"),
            port=int(os.getenv("REDIS_PORT", 6379)),
            decode_responses=True
        )
        
        self._init_groups()
    
    def _init_groups(self):
        for i in range(GROUP_COUNT):
            group = FanMessageGroup(i, self.redis)
            self.message_groups.append(group)
            group.start()
        print(f"已初始化 {GROUP_COUNT} 个消费者组，每组处理 {FANS_PER_GROUP} 台风机")
    
    def _on_connect(self, client, userdata, flags, rc):
        if rc == 0:
            print("MQTT连接成功")
            client.subscribe(Config.MQTT_TOPIC)
        else:
            print(f"MQTT连接失败，错误码: {rc}")
    
    def _on_message(self, client, userdata, msg):
        try:
            payload = json.loads(msg.payload.decode())
            fan_id = payload["fan_id"]
            
            group_id = self._get_group_for_fan(fan_id)
            if 0 <= group_id < len(self.message_groups):
                self.message_groups[group_id].add_message(payload)
            else:
                print(f"无效的组ID: {group_id} for fan: {fan_id}")
                
        except Exception as e:
            print(f"MQTT消息分发失败: {e}")
    
    def _get_group_for_fan(self, fan_id: str) -> int:
        try:
            fan_num = int(fan_id.replace("FAN-", ""))
            return (fan_num - 1) // FANS_PER_GROUP
        except:
            return 0
    
    def connect(self):
        try:
            self.client.connect(Config.MQTT_BROKER, Config.MQTT_PORT, 60)
            return True
        except Exception as e:
            print(f"连接MQTT失败: {e}")
            return False
    
    def start(self):
        self.client.loop_start()
        print("MQTT Gateway 已启动")
    
    def stop(self):
        self.client.loop_stop()
        self.client.disconnect()
        for group in self.message_groups:
            group.stop()
        self.redis.close()
        print("MQTT Gateway 已停止")
    
    def get_queue_sizes(self) -> List[int]:
        return [g.message_queue.qsize() for g in self.message_groups]
    
    def is_connected(self) -> bool:
        return self.client.is_connected()

if __name__ == "__main__":
    gateway = MQTTGateway()
    if gateway.connect():
        gateway.start()
        try:
            while True:
                import time
                time.sleep(1)
        except KeyboardInterrupt:
            gateway.stop()
