from datetime import datetime, timedelta
from typing import Dict, List, Tuple
from collections import deque
import numpy as np
import redis
import json
import threading
import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config.config_loader import ConfigLoader

REDIS_CHANNEL_DATA = "windfarm:raw_data"
REDIS_CHANNEL_HEALTH = "windfarm:health_score"

class DataFilter:
    def __init__(self, window_size: int = 5, sigma_threshold: float = 3.0):
        self.window_size = window_size
        self.sigma_threshold = sigma_threshold
        self.history: Dict[str, deque] = {}
    
    def _init_param(self, key: str):
        if key not in self.history:
            self.history[key] = deque(maxlen=self.window_size * 2)
    
    def _remove_outliers_3sigma(self, values: List[float]) -> List[float]:
        if len(values) < 3:
            return values
        
        values_array = np.array(values)
        mean = np.mean(values_array)
        std = np.std(values_array)
        
        if std == 0:
            return values
        
        lower_bound = mean - self.sigma_threshold * std
        upper_bound = mean + self.sigma_threshold * std
        
        filtered = values_array[(values_array >= lower_bound) & (values_array <= upper_bound)]
        return filtered.tolist()
    
    def _median_filter(self, values: List[float]) -> float:
        if not values:
            return 0
        
        window = values[-min(self.window_size, len(values)):]
        return float(np.median(window))
    
    def filter_value(self, fan_id: str, param: str, value: float) -> float:
        key = f"{fan_id}_{param}"
        self._init_param(key)
        self.history[key].append(value)
        
        if len(self.history[key]) < 3:
            return value
        
        values = list(self.history[key])
        filtered_values = self._remove_outliers_3sigma(values)
        
        if not filtered_values:
            filtered_values = values[-3:]
        
        return self._median_filter(filtered_values)

class HealthEvaluatorService:
    def __init__(self):
        self.config_loader = ConfigLoader()
        self.fan_data: Dict[str, deque] = {}
        self.fan_health_history: Dict[str, List[Tuple[datetime, float]]] = {}
        self.fan_filters: Dict[str, DataFilter] = {}
        self.filter_stats: Dict[str, Dict] = {}
        self.work_orders: List[Dict] = []
        self.order_counter = 0
        self.fan_order_cooldown: Dict[str, datetime] = {}
        self.cooldown_hours = 6
        
        self.redis = redis.Redis(
            host=os.getenv("REDIS_HOST", "localhost"),
            port=int(os.getenv("REDIS_PORT", 6379)),
            decode_responses=True
        )
        
        self.is_running = False
        self.thread = None
    
    def _init_fan(self, fan_id: str):
        if fan_id not in self.fan_data:
            window_size = self.config_loader.get_window_size(fan_id)
            filter_config = self.config_loader.get_filter_config(fan_id)
            
            self.fan_data[fan_id] = deque(maxlen=window_size)
            self.fan_health_history[fan_id] = []
            self.fan_filters[fan_id] = DataFilter(
                window_size=filter_config["window"],
                sigma_threshold=filter_config["sigma_threshold"]
            )
            self.filter_stats[fan_id] = {"total": 0, "filtered": 0}
    
    def _calculate_sliding_window_weight(self, window_size: int) -> np.ndarray:
        weights = np.linspace(0.5, 1.0, window_size)
        weights = weights / weights.sum()
        return weights
    
    def _average_sensors(self, sensors_data: Dict, fan_id: str) -> Dict:
        config = self.config_loader.get_fan_config(fan_id)
        thresholds = config.get("thresholds", {})
        params = list(thresholds.keys())
        avg_values = {}
        
        for param in params:
            values = []
            for sensor_data in sensors_data.values():
                if isinstance(sensor_data, dict):
                    values.append(sensor_data.get(param, 0))
                elif hasattr(sensor_data, param):
                    values.append(getattr(sensor_data, param))
            
            raw_avg = sum(values) / len(values) if values else 0
            
            self.filter_stats[fan_id]["total"] += 1
            filtered_avg = self.fan_filters[fan_id].filter_value(fan_id, param, raw_avg)
            
            if abs(filtered_avg - raw_avg) > raw_avg * 0.1:
                self.filter_stats[fan_id]["filtered"] += 1
            
            avg_values[param] = filtered_avg
        
        return avg_values
    
    def _calculate_health_score(self, fan_id: str) -> float:
        data_window = list(self.fan_data[fan_id])
        if len(data_window) < 10:
            return 95.0
        
        window_size = min(len(data_window), 60)
        recent_data = data_window[-window_size:]
        
        weights = self._calculate_sliding_window_weight(window_size)
        health_weights = self.config_loader.get_health_weights(fan_id)
        
        param_scores = {}
        
        for param, weight in health_weights.items():
            values = [d[1].get(param, 0) for d in recent_data]
            values_smoothed = self._smooth_series(values, window=3)
            change_rate = self._calculate_change_rate(values_smoothed, weights)
            
            recent_values = values_smoothed[-10:]
            recent_weights = weights[-10:] if len(values_smoothed) >= 10 else weights[:len(recent_values)]
            base_value = np.average(recent_values, weights=recent_weights) if len(recent_values) > 0 else values_smoothed[-1]
            
            param_scores[param] = self._param_health_score(base_value, change_rate, param, fan_id) * weight
        
        final_score = sum(param_scores.values())
        
        return round(final_score, 2)
    
    def _smooth_series(self, values: List[float], window: int = 3) -> List[float]:
        if len(values) < window:
            return values
        
        smoothed = []
        for i in range(len(values)):
            start = max(0, i - window // 2)
            end = min(len(values), i + window // 2 + 1)
            smoothed.append(float(np.median(values[start:end])))
        
        return smoothed
    
    def _calculate_change_rate(self, values: List[float], weights: np.ndarray) -> float:
        if len(values) < 2:
            return 0
        
        x = np.arange(len(values))
        slope, _ = np.polyfit(x, values, 1, w=weights[:len(values)])
        
        baseline = np.average(values, weights=weights[:len(values)])
        if baseline == 0:
            return 0
        
        return slope / baseline * 100
    
    def _param_health_score(self, current_value: float, change_rate: float, param: str, fan_id: str) -> float:
        thresholds = self.config_loader.get_thresholds(fan_id)
        param_threshold = thresholds.get(param, {"warning": 100, "critical": 200})
        
        warning = param_threshold.get("warning", 100)
        critical = param_threshold.get("critical", 200)
        
        value_score = 100
        if current_value > critical:
            value_score = 30
        elif current_value > warning:
            ratio = (current_value - warning) / (critical - warning)
            value_score = 70 - ratio * 40
        else:
            ratio = current_value / warning
            value_score = 100 - ratio * 20
        
        rate_score = 100
        if change_rate > 5:
            rate_score = 50
        elif change_rate > 2:
            rate_score = 80 - (change_rate - 2) * 10
        elif change_rate > 1:
            rate_score = 95 - (change_rate - 1) * 15
        
        return value_score * 0.7 + rate_score * 0.3
    
    def _can_create_order(self, fan_id: str) -> bool:
        if fan_id not in self.fan_order_cooldown:
            return True
        
        last_order = self.fan_order_cooldown[fan_id]
        elapsed = (datetime.now() - last_order).total_seconds() / 3600
        return elapsed >= self.cooldown_hours
    
    def generate_work_order(self, fan_id: str, health_score: float, details: Dict) -> Dict:
        if not self._can_create_order(fan_id):
            return None
        
        existing_orders = [wo for wo in self.work_orders if wo["fan_id"] == fan_id and wo["status"] == "pending"]
        if existing_orders:
            return None
        
        self.order_counter += 1
        
        if health_score < 40:
            priority = "critical"
            description = "齿轮箱严重故障，需立即停机检修"
        elif health_score < 60:
            priority = "high"
            description = "齿轮箱性能下降，建议安排维护"
        else:
            priority = "medium"
            description = "齿轮箱预防性维护"
        
        recommended_parts = self._recommend_parts(health_score, details)
        
        order = {
            "id": f"WO-{datetime.now().strftime('%Y%m%d')}-{self.order_counter:04d}",
            "fan_id": fan_id,
            "created_at": datetime.now().isoformat(),
            "priority": priority,
            "description": description,
            "health_score": health_score,
            "details": details,
            "recommended_parts": recommended_parts,
            "status": "pending",
            "scheduled_date": (datetime.now() + timedelta(days=3 if priority == "high" else 7)).isoformat()
        }
        
        self.work_orders.append(order)
        self.fan_order_cooldown[fan_id] = datetime.now()
        return order
    
    def _recommend_parts(self, health_score: float, details: Dict) -> List[Dict]:
        parts = []
        
        if details.get("ferrous_particles", 0) > 80:
            parts.append({
                "part_number": "GB-OIL-001",
                "name": "合成齿轮油 ISO VG 320",
                "quantity": "50L",
                "reason": "铁磁颗粒浓度高，建议换油"
            })
            parts.append({
                "part_number": "GB-FIL-001",
                "name": "油过滤芯",
                "quantity": "2个",
                "reason": "油液污染严重"
            })
        
        if details.get("moisture", 0) > 400:
            parts.append({
                "part_number": "GB-SEAL-001",
                "name": "输入轴油封套件",
                "quantity": "1套",
                "reason": "水分含量高，可能存在密封泄漏"
            })
        
        if details.get("acid_value", 0) > 1.5:
            parts.append({
                "part_number": "GB-ADD-001",
                "name": "抗氧化添加剂",
                "quantity": "5L",
                "reason": "酸值超标，油液氧化严重"
            })
        
        if health_score < 50:
            parts.append({
                "part_number": "GB-BEAR-001",
                "name": "行星轮轴承套件",
                "quantity": "1套",
                "reason": "健康评分低，建议检查轴承磨损"
            })
        
        return parts
    
    def process_data(self, message: Dict):
        fan_id = message["fan_id"]
        timestamp = datetime.fromisoformat(message["timestamp"])
        sensors = message["sensors"]
        
        self._init_fan(fan_id)
        
        avg_data = self._average_sensors(sensors, fan_id)
        self.fan_data[fan_id].append((timestamp, avg_data))
        
        health_score = self._calculate_health_score(fan_id)
        
        if len(self.fan_health_history[fan_id]) > 24 * 60 * 7:
            self.fan_health_history[fan_id] = self.fan_health_history[fan_id][-24 * 60 * 7:]
        
        result = {
            "fan_id": fan_id,
            "health_score": health_score,
            "timestamp": timestamp.isoformat(),
            "current_data": avg_data
        }
        
        self.redis.publish(REDIS_CHANNEL_HEALTH, json.dumps(result, ensure_ascii=False))
        
        if health_score < 60:
            self.generate_work_order(fan_id, health_score, avg_data)
        
        return result
    
    def start(self):
        self.is_running = True
        self.thread = threading.Thread(target=self._listen, daemon=True)
        self.thread.start()
        print("Health Evaluator Service 已启动")
    
    def _listen(self):
        pubsub = self.redis.pubsub()
        pubsub.subscribe(REDIS_CHANNEL_DATA)
        
        for message in pubsub.listen():
            if not self.is_running:
                break
            
            if message["type"] == "message":
                try:
                    data = json.loads(message["data"])
                    self.process_data(data)
                except Exception as e:
                    print(f"处理健康评分失败: {e}")
        
        pubsub.close()
    
    def stop(self):
        self.is_running = False
        self.redis.close()
        print("Health Evaluator Service 已停止")
    
    def get_health_score(self, fan_id: str) -> float:
        if fan_id in self.fan_health_history and self.fan_health_history[fan_id]:
            return self.fan_health_history[fan_id][-1][1]
        return 100.0
    
    def get_health_history(self, fan_id: str, hours: int = 168) -> List:
        if fan_id not in self.fan_health_history:
            return []
        
        cutoff = datetime.now() - timedelta(hours=hours)
        return [
            (ts.isoformat(), score) for ts, score in self.fan_health_history[fan_id]
            if ts >= cutoff
        ]
    
    def get_monthly_orders(self) -> List[Dict]:
        current_month = datetime.now().month
        return [
            wo for wo in self.work_orders
            if datetime.fromisoformat(wo["created_at"]).month == current_month
        ]

if __name__ == "__main__":
    service = HealthEvaluatorService()
    service.start()
    
    try:
        while True:
            import time
            time.sleep(1)
    except KeyboardInterrupt:
        service.stop()
