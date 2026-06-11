from pydantic import BaseModel
from typing import Optional, List, Dict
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
    vibration_contribution: float = 0.0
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
    inventory_status: Optional[Dict[str, dict]] = None
    purchase_requests: Optional[List[dict]] = None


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


class VibrationReading(BaseModel):
    turbine_id: str
    sensor_id: str
    vibration_rms: float
    peak_amplitude: float
    kurtosis: float
    crest_factor: float
    dominant_frequency: float
    gear_mesh_amplitude: float
    bpfo_amplitude: float
    bpfi_amplitude: float
    bsf_amplitude: float
    ftf_amplitude: float
    timestamp: Optional[datetime] = None


class VibrationSpectrum(BaseModel):
    turbine_id: str
    frequencies: List[float]
    amplitudes: List[float]
    envelope_frequencies: List[float]
    envelope_amplitudes: List[float]
    cwt_frequencies: List[float]
    cwt_times: List[float]
    cwt_coefficients: List[List[float]]
    fault_features: List[dict]
    gear_mesh_freq: float
    bearing_bpfo: float
    bearing_bpfi: float
    bearing_bsf: float
    bearing_ftf: float


class LifePrediction(BaseModel):
    turbine_id: str
    remaining_days: Optional[float]
    viscosity_remaining_days: Optional[float]
    acid_remaining_days: Optional[float]
    suggested_oil_change_date: Optional[str]
    confidence: str
    viscosity_trend_coeff: Optional[float]
    acid_trend_coeff: Optional[float]
    prediction_curve_viscosity: Optional[List[dict]]
    prediction_curve_acid: Optional[List[dict]]
    timestamp: datetime


class SparePartInventory(BaseModel):
    part_number: str
    part_name: str
    stock_quantity: int
    required_quantity: int
    status: str
    eta_days: Optional[int] = None


class PurchaseRequest(BaseModel):
    request_id: str
    part_number: str
    part_name: str
    quantity: int
    turbine_id: str
    order_id: str
    status: str = "pending"
    eta_days: Optional[int] = None
    created_at: datetime


class TurbineComparisonItem(BaseModel):
    turbine_id: str
    model: str
    install_year: int
    operating_hours: int
    health_history: List[dict]
    sensor_history: List[dict]
