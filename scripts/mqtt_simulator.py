import paho.mqtt.client as mqtt
import json
import time
import random
import argparse
import yaml
from datetime import datetime
from typing import Dict, List, Optional
import sys
import os

MQTT_BROKER = os.getenv("MQTT_BROKER", "localhost")
MQTT_PORT = int(os.getenv("MQTT_PORT", 1883))

class AnomalyProfile:
    def __init__(self, config: Dict):
        self.fan_ids = config.get("fan_ids", [])
        self.params = config.get("params", {})
        self.probability = config.get("probability", 0.1)
        self.start_time = config.get("start_time", 0)
        self.duration = config.get("duration", float("inf"))
        self._activated_at = None
    
    def is_active(self, elapsed: float) -> bool:
        if elapsed < self.start_time:
            return False
        if elapsed > self.start_time + self.duration:
            return False
        return True
    
    def apply(self, fan_id: str, param: str, value: float, elapsed: float) -> float:
        if fan_id not in self.fan_ids and "ALL" not in self.fan_ids:
            return value
        if not self.is_active(elapsed):
            return value
        if param not in self.params:
            return value
        if random.random() > self.probability:
            return value
        
        anomaly_config = self.params[param]
        mode = anomaly_config.get("mode", "spike")
        factor = anomaly_config.get("factor", 2.0)
        fixed_value = anomaly_config.get("value", None)
        
        if mode == "spike":
            return value * random.uniform(1.5, factor)
        elif mode == "drift":
            drift_rate = anomaly_config.get("rate", 0.01)
            return value * (1 + drift_rate * (elapsed - self.start_time))
        elif mode == "fixed":
            return fixed_value if fixed_value is not None else value
        elif mode == "noise":
            noise_level = anomaly_config.get("noise", 0.3)
            return value * random.uniform(1 - noise_level, 1 + noise_level)
        
        return value

class FanSimulator:
    def __init__(self, fan_id: int, config: Dict, anomaly_profiles: List[AnomalyProfile]):
        self.fan_id = fan_id
        self.fan_id_str = f"FAN-{fan_id:03d}"
        self.sensor_count = config.get("sensor_count", 10)
        self.report_interval = config.get("report_interval", 30)
        self.base_values = self._generate_base_values(config)
        self.degradation_rate = config.get("degradation_rate", 0.0001)
        self.anomaly_profiles = anomaly_profiles
        self._filter_for_this_fan = [p for p in anomaly_profiles if self.fan_id_str in p.fan_ids or "ALL" in p.fan_ids]
    
    def _generate_base_values(self, config: Dict) -> Dict:
        defaults = {
            "temperature": {"base": 55, "range": 10},
            "moisture": {"base": 150, "range": 50},
            "ferrous_particles": {"base": 20, "range": 10},
            "viscosity": {"base": 320, "range": 15},
            "acid_value": {"base": 0.8, "range": 0.2}
        }
        overrides = config.get("base_values", {})
        
        values = {}
        for param, default in defaults.items():
            if param in overrides:
                values[param] = random.uniform(
                    overrides[param].get("base", default["base"]) - overrides[param].get("range", default["range"]) / 2,
                    overrides[param].get("base", default["base"]) + overrides[param].get("range", default["range"]) / 2
                )
            else:
                values[param] = random.uniform(
                    default["base"] - default["range"] / 2,
                    default["base"] + default["range"] / 2
                )
        return values
    
    def generate_data(self, elapsed: float) -> Dict:
        data = {}
        for sensor_id in range(1, self.sensor_count + 1):
            sensor_data = {}
            noise_factor = 1 + (sensor_id - (self.sensor_count + 1) / 2) * 0.02
            
            for param, base in self.base_values.items():
                trend = 1 + elapsed / 3600 * self.degradation_rate
                noise = random.uniform(0.97, 1.03)
                value = base * trend * noise * noise_factor
                
                for profile in self._filter_for_this_fan:
                    value = profile.apply(self.fan_id_str, param, value, elapsed)
                
                sensor_data[param] = round(value, 4)
            
            data[f"sensor_{sensor_id:02d}"] = sensor_data
        
        return data

class SimulatorEngine:
    def __init__(self, config_path: Optional[str] = None):
        self.config = self._load_config(config_path)
        self.anomaly_profiles = self._load_anomaly_profiles()
        self.fans = self._create_fans()
        self.client = mqtt.Client(client_id="windfarm_simulator")
        self.client.on_connect = self._on_connect
        self.running = False
        self.start_time = None
    
    def _load_config(self, config_path: Optional[str]) -> Dict:
        defaults = {
            "fan_count": 80,
            "sensor_count": 10,
            "report_interval": 30,
            "degradation_rate": 0.0001,
            "mqtt_broker": MQTT_BROKER,
            "mqtt_port": MQTT_PORT,
            "anomaly_profiles": []
        }
        
        if config_path and os.path.exists(config_path):
            with open(config_path, "r", encoding="utf-8") as f:
                user_config = yaml.safe_load(f) or {}
            defaults.update(user_config)
        
        return defaults
    
    def _load_anomaly_profiles(self) -> List[AnomalyProfile]:
        profiles = []
        for profile_config in self.config.get("anomaly_profiles", []):
            profiles.append(AnomalyProfile(profile_config))
        return profiles
    
    def _create_fans(self) -> List[FanSimulator]:
        fan_count = self.config.get("fan_count", 80)
        fans = []
        for i in range(1, fan_count + 1):
            fans.append(FanSimulator(i, self.config, self.anomaly_profiles))
        return fans
    
    def _on_connect(self, client, userdata, flags, rc):
        if rc == 0:
            print("MQTT连接成功")
        else:
            print(f"MQTT连接失败，错误码: {rc}")
    
    def connect(self) -> bool:
        try:
            broker = self.config.get("mqtt_broker", MQTT_BROKER)
            port = self.config.get("mqtt_port", MQTT_PORT)
            self.client.connect(broker, port, 60)
            self.client.loop_start()
            return True
        except Exception as e:
            print(f"连接MQTT失败: {e}")
            return False
    
    def _publish_fan_data(self, fan: FanSimulator, elapsed: float):
        timestamp = time.time()
        data = fan.generate_data(elapsed)
        
        payload = {
            "fan_id": fan.fan_id_str,
            "timestamp": datetime.fromtimestamp(timestamp).isoformat(),
            "sensors": data
        }
        
        topic = f"windfarm/gearbox/{fan.fan_id_str}"
        self.client.publish(topic, json.dumps(payload), qos=1)
    
    def run(self):
        self.running = True
        self.start_time = time.time()
        report_interval = self.config.get("report_interval", 30)
        
        print(f"开始模拟 {len(self.fans)} 台风机数据上报")
        print(f"上报间隔: {report_interval}秒")
        print(f"异常场景数: {len(self.anomaly_profiles)}")
        
        publish_count = 0
        while self.running:
            loop_start = time.time()
            elapsed = loop_start - self.start_time
            
            for fan in self.fans:
                self._publish_fan_data(fan, elapsed)
            
            publish_count += 1
            loop_elapsed = time.time() - loop_start
            
            active_profiles = [p for p in self.anomaly_profiles if p.is_active(elapsed)]
            status = f"[{datetime.now().strftime('%H:%M:%S')}] 第{publish_count}次上报, 耗时{loop_elapsed:.2f}s"
            if active_profiles:
                status += f", 活跃异常场景: {len(active_profiles)}"
            print(status)
            
            sleep_time = max(0, report_interval - loop_elapsed)
            time.sleep(sleep_time)
    
    def stop(self):
        self.running = False
        self.client.loop_stop()
        self.client.disconnect()
        print("模拟器已停止")

def main():
    parser = argparse.ArgumentParser(description="风力发电机齿轮箱油液监测模拟器")
    parser.add_argument("--config", type=str, default=None, help="模拟器YAML配置文件路径")
    parser.add_argument("--fans", type=int, default=None, help="风机数量（覆盖配置文件）")
    parser.add_argument("--sensors", type=int, default=None, help="每台风机传感器数量")
    parser.add_argument("--interval", type=int, default=None, help="数据上报间隔（秒）")
    parser.add_argument("--anomaly", action="store_true", help="启用内置异常场景")
    args = parser.parse_args()
    
    engine = SimulatorEngine(args.config)
    
    if args.fans:
        engine.config["fan_count"] = args.fans
        engine.fans = engine._create_fans()
    if args.sensors:
        engine.config["sensor_count"] = args.sensors
    if args.interval:
        engine.config["report_interval"] = args.interval
    
    if args.anomaly and not engine.anomaly_profiles:
        engine.anomaly_profiles = [
            AnomalyProfile({
                "fan_ids": ["FAN-075", "FAN-076", "FAN-077"],
                "probability": 0.15,
                "start_time": 60,
                "params": {
                    "ferrous_particles": {"mode": "spike", "factor": 3.5},
                    "moisture": {"mode": "drift", "rate": 0.005}
                }
            }),
            AnomalyProfile({
                "fan_ids": ["FAN-060"],
                "probability": 0.2,
                "start_time": 120,
                "params": {
                    "moisture": {"mode": "fixed", "value": 550}
                }
            }),
            AnomalyProfile({
                "fan_ids": ["ALL"],
                "probability": 0.02,
                "start_time": 0,
                "params": {
                    "temperature": {"mode": "noise", "noise": 0.15}
                }
            })
        ]
        engine.fans = engine._create_fans()
    
    if not engine.connect():
        print("无法连接到MQTT Broker")
        sys.exit(1)
    
    try:
        engine.run()
    except KeyboardInterrupt:
        print("\n正在停止模拟器...")
        engine.stop()

if __name__ == "__main__":
    main()
