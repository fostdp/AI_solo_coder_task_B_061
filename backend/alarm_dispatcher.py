from datetime import datetime, timedelta
from typing import Dict, List, Callable
from collections import deque
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import redis
import json
import threading
import asyncio
import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config.config import Config
from config.config_loader import ConfigLoader

REDIS_CHANNEL_HEALTH = "windfarm:health_score"
REDIS_CHANNEL_ALERT = "windfarm:alert"

class EmailAggregator:
    def __init__(self, aggregation_window: int = 60):
        self.aggregation_window = aggregation_window
        self.pending_alerts: Dict[str, List[Dict]] = {}
        self.timers: Dict[str, threading.Timer] = {}
        self.is_running = False
        self.send_callback: Callable = None
    
    def set_send_callback(self, callback: Callable):
        self.send_callback = callback
    
    def start(self):
        self.is_running = True
    
    def stop(self):
        self.is_running = False
        for timer in self.timers.values():
            timer.cancel()
    
    def add_alert(self, alert: Dict):
        if not self.is_running or not self.send_callback:
            if self.send_callback:
                self.send_callback([alert])
            return
        
        alert_type = alert["type"]
        alert_level = alert["level"]
        key = f"{alert_level}_{alert_type}"
        
        if key not in self.pending_alerts:
            self.pending_alerts[key] = []
        
        self.pending_alerts[key].append(alert)
        
        if key in self.timers and self.timers[key].is_alive():
            return
        
        def send_after_delay():
            if key in self.pending_alerts and self.pending_alerts[key]:
                alerts_to_send = self.pending_alerts.pop(key, [])
                if alerts_to_send and self.send_callback:
                    self.send_callback(alerts_to_send)
        
        self.timers[key] = threading.Timer(self.aggregation_window, send_after_delay)
        self.timers[key].start()

class AlertDispatcherService:
    def __init__(self):
        self.config_loader = ConfigLoader()
        self.fan_threshold_data: Dict[str, Dict[str, deque]] = {}
        self.fan_moisture_history: Dict[str, deque] = {}
        self.active_alerts: List[Dict] = []
        self.alert_history: List[Dict] = []
        self.alert_counter = 0
        self.email_aggregator = EmailAggregator(aggregation_window=60)
        self.email_stats = {"sent": 0, "aggregated": 0}
        
        self.redis = redis.Redis(
            host=os.getenv("REDIS_HOST", "localhost"),
            port=int(os.getenv("REDIS_PORT", 6379)),
            decode_responses=True
        )
        
        self.websocket_callbacks: List[Callable] = []
        
        self.is_running = False
        self.thread = None
        
        self.email_aggregator.set_send_callback(self._send_aggregated_email_sync)
        self.email_aggregator.start()
    
    def _init_fan(self, fan_id: str):
        if fan_id not in self.fan_threshold_data:
            thresholds = self.config_loader.get_thresholds(fan_id)
            self.fan_threshold_data[fan_id] = {
                param: deque(maxlen=20) for param in thresholds.keys()
            }
            self.fan_moisture_history[fan_id] = deque(maxlen=30)
    
    def add_websocket_callback(self, callback: Callable):
        self.websocket_callbacks.append(callback)
    
    def _broadcast_to_websockets(self, alert: Dict):
        for callback in self.websocket_callbacks:
            try:
                callback(alert)
            except Exception as e:
                print(f"WebSocket回调失败: {e}")
    
    def check_alerts(self, fan_id: str, sensor_data: Dict, health_score: float) -> List[Dict]:
        self._init_fan(fan_id)
        new_alerts = []
        
        level1_alerts = self._check_level1_alerts(fan_id, sensor_data)
        new_alerts.extend(level1_alerts)
        
        level2_alert = self._check_level2_alert(fan_id, health_score, sensor_data)
        if level2_alert:
            new_alerts.append(level2_alert)
        
        level3_alert = self._check_level3_alert(fan_id, sensor_data)
        if level3_alert:
            new_alerts.append(level3_alert)
        
        for alert in new_alerts:
            if not self._is_duplicate_alert(alert):
                self.active_alerts.append(alert)
                self.alert_history.append(alert)
                
                self.redis.publish(REDIS_CHANNEL_ALERT, json.dumps(alert, ensure_ascii=False))
                
                self._broadcast_to_websockets(alert)
                
                self.email_aggregator.add_alert(alert)
        
        return new_alerts
    
    def _check_level1_alerts(self, fan_id: str, avg_data: Dict) -> List[Dict]:
        alerts = []
        thresholds = self.config_loader.get_thresholds(fan_id)
        
        for param, param_threshold in thresholds.items():
            value = avg_data.get(param, 0)
            self.fan_threshold_data[fan_id][param].append((datetime.now(), value))
            
            warning = param_threshold.get("warning", 100)
            unit = param_threshold.get("unit", "")
            
            if value >= warning:
                duration = self._calculate_exceed_duration(fan_id, param, warning)
                
                if duration >= 10:
                    self.alert_counter += 1
                    alert = {
                        "id": f"ALT-{datetime.now().strftime('%Y%m%d')}-{self.alert_counter:04d}",
                        "fan_id": fan_id,
                        "level": 1,
                        "level_name": "一级告警",
                        "type": f"parameter_{param}",
                        "param": param,
                        "value": value,
                        "threshold": warning,
                        "unit": unit,
                        "message": f"{param}超过阈值持续10分钟: 当前值{value:.2f}{unit}",
                        "timestamp": datetime.now().isoformat(),
                        "acknowledged": False
                    }
                    alerts.append(alert)
        
        return alerts
    
    def _check_level2_alert(self, fan_id: str, health_score: float, avg_data: Dict) -> Dict:
        if health_score < 60:
            self.alert_counter += 1
            return {
                "id": f"ALT-{datetime.now().strftime('%Y%m%d')}-{self.alert_counter:04d}",
                "fan_id": fan_id,
                "level": 2,
                "level_name": "二级告警",
                "type": "health_score",
                "health_score": health_score,
                "message": f"健康评分低于60分: 当前评分{health_score:.2f}分，建议立即安排维护",
                "timestamp": datetime.now().isoformat(),
                "acknowledged": False
            }
        return None
    
    def _check_level3_alert(self, fan_id: str, avg_data: Dict) -> Dict:
        moisture = avg_data.get("moisture", 0)
        self.fan_moisture_history[fan_id].append((datetime.now(), moisture))
        
        if moisture > 500 and self._is_moisture_rising(fan_id):
            self.alert_counter += 1
            return {
                "id": f"ALT-{datetime.now().strftime('%Y%m%d')}-{self.alert_counter:04d}",
                "fan_id": fan_id,
                "level": 3,
                "level_name": "三级告警",
                "type": "moisture_critical",
                "moisture": moisture,
                "message": f"水分含量超过500ppm且持续上升: 当前值{moisture:.2f}ppm，可能存在严重泄漏",
                "timestamp": datetime.now().isoformat(),
                "acknowledged": False
            }
        return None
    
    def _calculate_exceed_duration(self, fan_id: str, param: str, threshold: float) -> float:
        history = self.fan_threshold_data[fan_id][param]
        if len(history) < 2:
            return 0
        
        exceed_start = None
        for i, (ts, val) in enumerate(reversed(history)):
            if val >= threshold:
                exceed_start = ts
            else:
                break
        
        if exceed_start:
            duration = (datetime.now() - exceed_start).total_seconds() / 60
            return duration
        return 0
    
    def _is_moisture_rising(self, fan_id: str) -> bool:
        history = list(self.fan_moisture_history[fan_id])
        if len(history) < 10:
            return False
        
        recent = history[-10:]
        values = [v for _, v in recent]
        
        first_half = sum(values[:5]) / 5
        second_half = sum(values[5:]) / 5
        
        return second_half > first_half * 1.1
    
    def _is_duplicate_alert(self, new_alert: Dict) -> bool:
        recent_alerts = [
            a for a in self.active_alerts
            if a["fan_id"] == new_alert["fan_id"] and a["type"] == new_alert["type"]
        ]
        
        for alert in recent_alerts:
            old_time = datetime.fromisoformat(alert["timestamp"])
            new_time = datetime.fromisoformat(new_alert["timestamp"])
            if (new_time - old_time).total_seconds() < 3600:
                return True
        
        return False
    
    def _send_aggregated_email_sync(self, alerts: List[Dict]):
        if not alerts:
            return
        
        try:
            msg = MIMEMultipart()
            msg["From"] = Config.SMTP_USER
            msg["To"] = ", ".join(Config.ALERT_EMAIL_RECIPIENTS)
            
            if len(alerts) == 1:
                alert = alerts[0]
                msg["Subject"] = f"[{alert['level_name']}] {alert['fan_id']} - {alert['message'][:50]}"
            else:
                level_names = {1: "一级", 2: "二级", 3: "三级"}
                level = alerts[0]["level"]
                msg["Subject"] = f"[聚合告警] {len(alerts)}条{level_names.get(level, '')}告警 - {datetime.now().strftime('%H:%M')}"
            
            body = self._generate_aggregated_email_body(alerts)
            msg.attach(MIMEText(body, "html"))
            
            with smtplib.SMTP(Config.SMTP_SERVER, Config.SMTP_PORT) as server:
                server.starttls()
                server.login(Config.SMTP_USER, Config.SMTP_PASSWORD)
                server.send_message(msg)
            
            self.email_stats["sent"] += 1
            self.email_stats["aggregated"] += len(alerts) - 1
            print(f"聚合邮件已发送: {len(alerts)}条告警, 累计节省{self.email_stats['aggregated']}封邮件")
            
        except Exception as e:
            print(f"发送聚合告警邮件失败: {e}")
    
    def _generate_aggregated_email_body(self, alerts: List[Dict]) -> str:
        level_colors = {1: "#f59e0b", 2: "#f97316", 3: "#ef4444"}
        level_names = {1: "一级告警", 2: "二级告警", 3: "三级告警"}
        
        alert_groups = {}
        for alert in alerts:
            fan_id = alert["fan_id"]
            if fan_id not in alert_groups:
                alert_groups[fan_id] = []
            alert_groups[fan_id].append(alert)
        
        alerts_html = ""
        for fan_id, fan_alerts in alert_groups.items():
            alerts_html += f"<div style='margin-bottom: 20px; padding: 15px; background: rgba(255,255,255,0.05); border-radius: 8px;'>"
            alerts_html += f"<h4 style='margin: 0 0 10px 0; color: #00d4ff;'>{fan_id}</h4>"
            alerts_html += "<ul style='margin: 0; padding-left: 20px;'>"
            
            for alert in fan_alerts:
                color = level_colors.get(alert["level"], "#888")
                alerts_html += f"<li style='margin: 5px 0;'><span style='color: {color}; font-weight: bold;'>[{level_names.get(alert['level'], '未知')}]</span> {alert['message']} <small style='color: #888;'>{alert['timestamp']}</small></li>"
            
            alerts_html += "</ul></div>"
        
        html = f"""
        <html>
        <head>
            <style>
                body {{ font-family: Arial, sans-serif; background: #1a1a2e; color: #e0e0e0; padding: 20px; }}
                .header {{ background: linear-gradient(90deg, #00d4ff, #7c3aed); padding: 20px; border-radius: 8px; margin-bottom: 20px; }}
                .header h2 {{ margin: 0; color: white; }}
            </style>
        </head>
        <body>
            <div class="header">
                <h2>⚠️ 告警通知 ({len(alerts)}条)</h2>
                <p style="margin: 10px 0 0 0; color: rgba(255,255,255,0.8);">
                    时间范围: {alerts[0]['timestamp']} - {alerts[-1]['timestamp']}
                </p>
            </div>
            
            <div style="background: #16213e; padding: 20px; border-radius: 8px;">
                <h3 style="margin-top: 0;">告警详情</h3>
                {alerts_html}
            </div>
            
            <div style="margin-top: 20px; padding-top: 20px; border-top: 1px solid rgba(255,255,255,0.1); color: #888; font-size: 12px;">
                <p>此邮件由系统自动发送，请及时处理。</p>
                <p>聚合策略：1分钟内同类型告警合并发送</p>
            </div>
        </body>
        </html>
        """
        return html
    
    def process_health_data(self, message: Dict):
        fan_id = message["fan_id"]
        health_score = message["health_score"]
        current_data = message["current_data"]
        
        self.check_alerts(fan_id, current_data, health_score)
    
    def start(self):
        self.is_running = True
        self.thread = threading.Thread(target=self._listen, daemon=True)
        self.thread.start()
        print("Alert Dispatcher Service 已启动")
    
    def _listen(self):
        pubsub = self.redis.pubsub()
        pubsub.subscribe(REDIS_CHANNEL_HEALTH)
        
        for message in pubsub.listen():
            if not self.is_running:
                break
            
            if message["type"] == "message":
                try:
                    data = json.loads(message["data"])
                    self.process_health_data(data)
                except Exception as e:
                    print(f"处理告警失败: {e}")
        
        pubsub.close()
    
    def stop(self):
        self.is_running = False
        self.email_aggregator.stop()
        self.redis.close()
        print("Alert Dispatcher Service 已停止")
    
    def get_active_alerts(self) -> List[Dict]:
        return self.active_alerts
    
    def get_alert_history(self, hours: int = 24) -> List[Dict]:
        cutoff = datetime.now() - timedelta(hours=hours)
        return [
            a for a in self.alert_history
            if datetime.fromisoformat(a["timestamp"]) >= cutoff
        ]
    
    def acknowledge_alert(self, alert_id: str) -> bool:
        for alert in self.active_alerts:
            if alert["id"] == alert_id:
                alert["acknowledged"] = True
                return True
        return False
    
    def get_email_stats(self) -> Dict:
        return self.email_stats

if __name__ == "__main__":
    service = AlertDispatcherService()
    service.start()
    
    try:
        while True:
            import time
            time.sleep(1)
    except KeyboardInterrupt:
        service.stop()
