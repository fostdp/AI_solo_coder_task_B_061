from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime


class SensorReading(BaseModel):
    turbine_id: str
    sensor_id: str
    oil_temperature: float
    moisture_content: float
    ferromagnetic_particles: float
    viscosity: float
    acid_value: float
    timestamp: Optional[datetime] = None


class HealthScore(BaseModel):
    turbine_id: str
    score: float
    ferromagnetic_contribution: float
    acid_contribution: float
    timestamp: datetime


class Alert(BaseModel):
    turbine_id: str
    level: int
    alert_type: str
    message: str
    parameter: str
    value: float
    threshold: float
    timestamp: datetime


class WorkOrder(BaseModel):
    turbine_id: str
    order_id: str
    health_score: float
    reason: str
    spare_parts: List[str]
    priority: str
    created_at: datetime
    status: str = "pending"


class TurbineStatus(BaseModel):
    turbine_id: str
    health_score: float
    status: str
    last_reading: Optional[SensorReading] = None


class MaintenancePlanItem(BaseModel):
    turbine_id: str
    planned_date: str
    work_type: str
    priority: str
    spare_parts: List[str]
