"""Pydantic schemas for the Adaptive Zero-Install Ambulance Green Wave System."""
from enum import Enum
from typing import Any, Dict, List, Optional
import time
from pydantic import BaseModel, Field, field_validator


class SignalState(str, Enum):
    NORMAL = "NORMAL"
    FLUSH = "FLUSH"         # Preempted Green for Ambulance
    RECOVERY = "RECOVERY"   # 5-min compensation for cross-traffic


class ApproachVector(str, Enum):
    NORTH = "NORTH"
    SOUTH = "SOUTH"
    EAST = "EAST"
    WEST = "WEST"


class EventCategory(str, Enum):
    ACOUSTIC_DETECTED = "ACOUSTIC_DETECTED"
    ACOUSTIC_IGNORED = "ACOUSTIC_IGNORED"
    GPS_DETECTED = "GPS_DETECTED"
    EMERGENCY_PREEMPTION = "EMERGENCY_PREEMPTION"
    PREEMPTION_CONFLICT = "PREEMPTION_CONFLICT"
    ZERO_INSTALL_ALERT = "ZERO_INSTALL_ALERT"
    CONSTABLE_ESCALATION = "CONSTABLE_ESCALATION"
    ESCALATION_ACKNOWLEDGED = "ESCALATION_ACKNOWLEDGED"
    ESCALATION_RESOLVED = "ESCALATION_RESOLVED"
    JUNCTION_CLEARANCE = "JUNCTION_CLEARANCE"
    RECOVERY_INITIATED = "RECOVERY_INITIATED"
    SYSTEM_RESTORED = "SYSTEM_RESTORED"
    MANUAL_OVERRIDE = "MANUAL_OVERRIDE"
    MQTT_STATUS = "MQTT_STATUS"
    DEMO_RESET = "DEMO_RESET"


class EscalationStatus(str, Enum):
    ACTIVE = "ACTIVE"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    RESOLVED = "RESOLVED"


class DataSourceType(str, Enum):
    SIMULATED = "SIMULATED"
    ACOUSTIC_EDGE = "ACOUSTIC_EDGE"
    MANUAL_INPUT = "MANUAL_INPUT"
    TRAFFIC_API = "TRAFFIC_API"


class Junction(BaseModel):
    id: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=120)
    lat: float = Field(..., ge=-90.0, le=90.0)
    lon: float = Field(..., ge=-180.0, le=180.0)
    lanes: int = Field(default=2, ge=1, le=8)
    saturation_flow_vps: float = Field(default=0.55, gt=0.05, le=2.0)
    default_queue_vehicles: int = Field(default=32, ge=0, le=300)
    state: SignalState = SignalState.NORMAL
    active_green_vector: Optional[ApproachVector] = None
    queue_density_vehicles: int = Field(default=0, ge=0, le=500)
    queue_data_source: DataSourceType = DataSourceType.SIMULATED
    flush_duration_sec: int = Field(default=0, ge=0, le=90)
    flush_started_at: Optional[float] = None
    flush_ends_at: Optional[float] = None
    recovery_ends_at: Optional[float] = None
    perpendicular_bonus_sec: int = Field(default=0, ge=0, le=60)
    preempted_by: Optional[str] = None
    last_trigger_source: Optional[str] = None
    last_event_id: Optional[str] = None
    command_version: int = 0
    last_updated_at: float = Field(default_factory=time.time)
    last_hw_ack_at: Optional[float] = None
    last_hw_mode: Optional[str] = None


class AmbulanceTelemetry(BaseModel):
    ambulance_id: str = Field(..., min_length=2, max_length=40)
    lat: float = Field(..., ge=-90.0, le=90.0)
    lon: float = Field(..., ge=-180.0, le=180.0)
    speed_kmh: float = Field(..., ge=0.0, le=220.0)
    heading: ApproachVector
    route_junction_ids: List[str] = Field(default_factory=list)
    siren_active: bool = True
    queue_density_vehicles: Optional[int] = Field(default=None, ge=0, le=500)
    timestamp: float = Field(default_factory=time.time)
    is_simulated: bool = True

    @field_validator("route_junction_ids")
    @classmethod
    def deduplicate_route(cls, value: List[str]) -> List[str]:
        seen = set()
        result = []
        for item in value:
            cleaned = item.strip()
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                result.append(cleaned)
        return result


class AmbulanceStatus(AmbulanceTelemetry):
    next_junction_id: Optional[str] = None
    next_junction_name: Optional[str] = None
    distance_to_next_m: Optional[float] = None
    eta_to_next_sec: Optional[int] = None
    is_stalled: bool = False


class AcousticTriggerPayload(BaseModel):
    node_id: str = Field(..., min_length=2, max_length=40)
    junction_id: str = Field(..., min_length=2, max_length=32)
    approach_vector: ApproachVector
    doppler_approaching: bool
    confidence: float = Field(..., ge=0.0, le=1.0)
    queue_density_vehicles: int = Field(default=35, ge=0, le=500)
    timestamp: float = Field(default_factory=time.time)
    source: str = Field(default="EDGE_ACOUSTIC_HTTP")


class QueueCalculationRequest(BaseModel):
    queue_vehicles: int = Field(..., ge=0, le=500)
    lanes: int = Field(default=3, ge=1, le=8)
    saturation_flow_vps: float = Field(default=0.55, gt=0.05, le=2.0)
    startup_lost_time_sec: float = Field(default=4.0, ge=0.0, le=20.0)
    data_source: DataSourceType = DataSourceType.MANUAL_INPUT


class QueueCalculationResult(BaseModel):
    queue_vehicles: int
    lanes: int
    saturation_flow_vps: float
    effective_flow_vps: float
    startup_lost_time_sec: float
    raw_drain_time_sec: float
    flush_duration_sec: int
    min_clamp_sec: int
    max_clamp_sec: int
    was_clamped: bool
    data_source: DataSourceType
    is_simulated: bool


class BeatConstable(BaseModel):
    constable_id: str
    name: str
    badge: str
    lat: float = Field(..., ge=-90.0, le=90.0)
    lon: float = Field(..., ge=-180.0, le=180.0)
    junction_id: str
    status: str = "ON_DUTY"


class EscalationAlert(BaseModel):
    alert_id: str
    ambulance_id: str
    junction_id: str
    junction_name: str
    constable: BeatConstable
    lat: float
    lon: float
    junction_lat: float
    junction_lon: float
    speed_kmh: float
    distance_to_junction_m: float
    distance_to_constable_m: float
    location_pin_radius_m: float = 50.0
    reason: str
    status: EscalationStatus = EscalationStatus.ACTIVE
    notification_adapter: str = "MOCK_POLICE_DISPATCH_ADAPTER"
    real_officer_notified: bool = False
    created_at: float = Field(default_factory=time.time)
    acknowledged_at: Optional[float] = None
    resolved_at: Optional[float] = None


class AlertChannelResult(BaseModel):
    adapter: str
    mode: str  # "SIMULATED_ADAPTER" or "LIVE_WEBHOOK"
    live_credentials_configured: bool
    delivery_status: str
    payload: Dict[str, Any]


class ZeroInstallAlertRecord(BaseModel):
    alert_id: str
    timestamp: float
    ambulance_id: str
    junction_id: str
    junction_name: str
    eta_seconds: int
    status: str
    is_simulated: bool = True
    channels: Dict[str, AlertChannelResult]


class CorridorEvent(BaseModel):
    event_id: str
    timestamp: float = Field(default_factory=time.time)
    category: EventCategory
    severity: str = "INFO"  # INFO, WARNING, CRITICAL, SUCCESS
    title: str
    message: str
    junction_id: Optional[str] = None
    ambulance_id: Optional[str] = None
    source: str = "SYSTEM"
    metadata: Dict[str, Any] = Field(default_factory=dict)


class ManualOverrideRequest(BaseModel):
    state: SignalState
    vector: ApproachVector = ApproachVector.NORTH
    flush_duration_sec: Optional[int] = Field(default=None, ge=15, le=90)
    queue_density_vehicles: Optional[int] = Field(default=None, ge=0, le=500)
    operator_id: str = Field(default="ICCC-DEMO-OPERATOR", max_length=60)
    reason: str = Field(default="Authorized demo control room override", max_length=200)


class DemoFlushRequest(BaseModel):
    queue_vehicles: int = Field(default=42, ge=0, le=500)
    vector: ApproachVector = ApproachVector.NORTH
    startup_lost_time_sec: float = Field(default=4.0, ge=0.0, le=20.0)
