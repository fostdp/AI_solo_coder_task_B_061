from pydantic import BaseModel
from datetime import datetime
from typing import Dict, List, Optional

class SensorData(BaseModel):
    temperature: float
    moisture: float
    ferrous_particles: float
    viscosity: float
    acid_value: float

class GearboxData(BaseModel):
    fan_id: str
    timestamp: str
    sensors: Dict[str, SensorData]

class HealthScore(BaseModel):
    fan_id: str
    score: float
    timestamp: datetime
    details: Dict[str, float]

class MaintenanceOrder(BaseModel):
    id: str
    fan_id: str
    created_at: datetime
    priority: str
    description: str
    recommended_parts: List[Dict[str, str]]
    status: str = "pending"

class Alert(BaseModel):
    id: str
    fan_id: str
    level: int
    type: str
    message: str
    timestamp: datetime
    acknowledged: bool = False

class FanStatus(BaseModel):
    fan_id: str
    health_score: float
    health_level: str
    last_update: datetime
    current_values: Dict[str, float]
