"""Core 5-module domain engines for the Green Wave system."""
from abc import ABC, abstractmethod
import math
import time
import uuid
from typing import Dict, List, Optional, Tuple

from models import (
    AlertChannelResult,
    AmbulanceStatus,
    AmbulanceTelemetry,
    BeatConstable,
    DataSourceType,
    EscalationAlert,
    EscalationStatus,
    Junction,
    QueueCalculationResult,
    SignalState,
    ZeroInstallAlertRecord,
)


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two WGS-84 coordinates in meters."""
    earth_radius_m = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    )
    return 2.0 * earth_radius_m * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


class QueueFlushEngine:
    """Module 2: Calculates dynamic queue-drain time (15s to 90s) instead of static distance."""

    @staticmethod
    def calculate_flush_seconds(
        queue_vehicles: int,
        lanes: int,
        saturation_flow_vps: float,
        startup_lost_time_sec: float = 4.0,
        min_sec: int = 15,
        max_sec: int = 90,
    ) -> int:
        breakdown = QueueFlushEngine.calculate_breakdown(
            queue_vehicles=queue_vehicles,
            lanes=lanes,
            saturation_flow_vps=saturation_flow_vps,
            startup_lost_time_sec=startup_lost_time_sec,
            min_sec=min_sec,
            max_sec=max_sec,
        )
        return breakdown.flush_duration_sec

    @staticmethod
    def calculate_breakdown(
        queue_vehicles: int,
        lanes: int,
        saturation_flow_vps: float,
        startup_lost_time_sec: float = 4.0,
        min_sec: int = 15,
        max_sec: int = 90,
        data_source: DataSourceType = DataSourceType.SIMULATED,
    ) -> QueueCalculationResult:
        safe_queue = max(0, queue_vehicles)
        safe_lanes = max(1, lanes)
        safe_sat = max(0.05, saturation_flow_vps)
        effective_flow = max(safe_lanes * safe_sat, 0.2)
        raw_drain_time = (safe_queue / effective_flow) + max(0.0, startup_lost_time_sec)
        ceiled = math.ceil(raw_drain_time)
        clamped = int(max(min_sec, min(max_sec, ceiled)))

        return QueueCalculationResult(
            queue_vehicles=safe_queue,
            lanes=safe_lanes,
            saturation_flow_vps=round(safe_sat, 3),
            effective_flow_vps=round(effective_flow, 3),
            startup_lost_time_sec=round(max(0.0, startup_lost_time_sec), 2),
            raw_drain_time_sec=round(raw_drain_time, 2),
            flush_duration_sec=clamped,
            min_clamp_sec=min_sec,
            max_clamp_sec=max_sec,
            was_clamped=(clamped != ceiled),
            data_source=data_source,
            is_simulated=(data_source != DataSourceType.TRAFFIC_API),
        )


# --- Module 3: Zero-Install Alert Hub Adapters ---

class AlertChannelAdapter(ABC):
    """Interface for pluggable downstream alert distribution adapters."""

    adapter_name: str

    @abstractmethod
    def is_live_configured(self) -> bool:
        """Whether real partner credentials/endpoints are configured."""

    @abstractmethod
    def dispatch(
        self, ambulance_id: str, junction: Junction, eta_sec: int
    ) -> AlertChannelResult:
        """Build and (in live mode) dispatch an alert payload."""


class MockNavigationAdapter(AlertChannelAdapter):
    """Adapter for Mappls / Google Maps partner traffic incident feeds (simulated by default)."""

    adapter_name = "navigation_apis"

    def __init__(self, google_maps_key: str = "", mappls_key: str = ""):
        self.google_maps_key = google_maps_key
        self.mappls_key = mappls_key

    def is_live_configured(self) -> bool:
        return bool(self.google_maps_key or self.mappls_key)

    def dispatch(
        self, ambulance_id: str, junction: Junction, eta_sec: int
    ) -> AlertChannelResult:
        live = self.is_live_configured()
        return AlertChannelResult(
            adapter="NavigationPartnerAdapter (Google Maps / Mappls)",
            mode="CONFIGURED_DRY_RUN" if live else "SIMULATED_ADAPTER",
            live_credentials_configured=live,
            delivery_status="SIMULATED_DISPATCH",
            payload={
                "targets": ["Google_Maps_Partner_Feed", "Mappls_Live_Incident"],
                "geofence_radius_m": 600,
                "junction_id": junction.id,
                "lat": junction.lat,
                "lon": junction.lon,
                "banner": f"EMERGENCY CORRIDOR: Yield for Ambulance near {junction.name} (ETA {eta_sec}s)",
                "note": "No live partner incident API call was sent in demo mode.",
            },
        )


class MockGigFleetAdapter(AlertChannelAdapter):
    """Adapter for gig-worker & ride-hailing SDK broadcasts (simulated by default)."""

    adapter_name = "gig_fleet_sdks"

    def __init__(self, swiggy_webhook: str = "", zomato_webhook: str = ""):
        self.swiggy_webhook = swiggy_webhook
        self.zomato_webhook = zomato_webhook

    def is_live_configured(self) -> bool:
        return bool(self.swiggy_webhook or self.zomato_webhook)

    def dispatch(
        self, ambulance_id: str, junction: Junction, eta_sec: int
    ) -> AlertChannelResult:
        live = self.is_live_configured()
        return AlertChannelResult(
            adapter="GigFleetBroadcastAdapter (Swiggy / Zomato / Uber / Ola)",
            mode="CONFIGURED_DRY_RUN" if live else "SIMULATED_ADAPTER",
            live_credentials_configured=live,
            delivery_status="SIMULATED_DISPATCH",
            payload={
                "targets": ["Swiggy_Rider_SDK", "Zomato_Fleet_Push", "Uber_Ola_Driver_Alert"],
                "audio_chime": "AMBULANCE_APPROACHING_CLEAR_LANE",
                "priority": "CRITICAL",
                "eta_seconds": eta_sec,
                "note": "Mock fleet payload generated; no external fleet SDK was called.",
            },
        )


class MockVMSAdapter(AlertChannelAdapter):
    """Adapter for roadside LED Variable Message Signs & directional acoustic horns."""

    adapter_name = "roadside_vms_hardware"

    def is_live_configured(self) -> bool:
        return False

    def dispatch(
        self, ambulance_id: str, junction: Junction, eta_sec: int
    ) -> AlertChannelResult:
        return AlertChannelResult(
            adapter="RoadsideVMSAndHornAdapter (ESP32 LED / VMS)",
            mode="SIMULATED_ADAPTER",
            live_credentials_configured=False,
            delivery_status="MQTT_LINKED_DEMO_LED",
            payload={
                "led_board_text": f"<<< AMBULANCE {eta_sec}s | CLEAR LANE >>>",
                "directional_horn_active": True,
                "junction_id": junction.id,
                "note": "Drives blue VMS_ALERT LED on connected Wokwi ESP32 node when MQTT is active.",
            },
        )


class ZeroInstallAlertHub:
    """Module 3: Centralized alert hub with deduplication and adapter architecture."""

    def __init__(
        self,
        adapters: Optional[List[AlertChannelAdapter]] = None,
        dedup_window_sec: float = 15.0,
        max_history: int = 100,
    ):
        self.adapters: List[AlertChannelAdapter] = adapters or [
            MockNavigationAdapter(),
            MockGigFleetAdapter(),
            MockVMSAdapter(),
        ]
        self.dedup_window_sec = dedup_window_sec
        self.max_history = max_history
        self.alert_log: List[ZeroInstallAlertRecord] = []
        self._last_sent: Dict[Tuple[str, str], float] = {}

    def broadcast_corridor_alert(
        self,
        ambulance_id: str,
        junction: Junction,
        eta_sec: int,
        force: bool = False,
    ) -> Optional[ZeroInstallAlertRecord]:
        now = time.time()
        dedup_key = (ambulance_id, junction.id)
        if not force and dedup_key in self._last_sent:
            if (now - self._last_sent[dedup_key]) < self.dedup_window_sec:
                return None

        self._last_sent[dedup_key] = now
        channels: Dict[str, AlertChannelResult] = {}
        for adapter in self.adapters:
            channels[adapter.adapter_name] = adapter.dispatch(
                ambulance_id, junction, max(0, int(eta_sec))
            )

        record = ZeroInstallAlertRecord(
            alert_id=f"ALT-{uuid.uuid4().hex[:8].upper()}",
            timestamp=now,
            ambulance_id=ambulance_id,
            junction_id=junction.id,
            junction_name=junction.name,
            eta_seconds=max(0, int(eta_sec)),
            status="SIMULATED_BROADCAST",
            is_simulated=True,
            channels=channels,
        )
        self.alert_log.append(record)
        if len(self.alert_log) > self.max_history:
            self.alert_log = self.alert_log[-self.max_history :]
        return record

    def reset(self):
        self.alert_log.clear()
        self._last_sent.clear()


# --- Module 4: Choke-Point Escalation ---

class PoliceNotificationAdapter(ABC):
    """Interface for police / traffic control notification dispatch."""

    name: str

    @abstractmethod
    def notify(self, alert: EscalationAlert) -> bool:
        """Returns True ONLY if a real external officer notification occurred."""


class MockPoliceNotificationAdapter(PoliceNotificationAdapter):
    """Demo notification adapter. Explicitly does NOT contact real police."""

    name = "MOCK_POLICE_DISPATCH_ADAPTER"

    def notify(self, alert: EscalationAlert) -> bool:
        return False


class ChokePointEscalationEngine:
    """Module 4: Detects stalls (<10 km/h in active green zone) & escalates to nearest beat constable."""

    def __init__(
        self,
        constables: List[BeatConstable],
        stall_speed_kmh: float = 10.0,
        zone_radius_m: float = 350.0,
        pin_radius_m: float = 50.0,
        notification_adapter: Optional[PoliceNotificationAdapter] = None,
        max_history: int = 100,
    ):
        self.constables = constables
        self.stall_speed_kmh = stall_speed_kmh
        self.zone_radius_m = zone_radius_m
        self.pin_radius_m = pin_radius_m
        self.notification_adapter = notification_adapter or MockPoliceNotificationAdapter()
        self.max_history = max_history
        self.active_escalations: Dict[str, EscalationAlert] = {}
        self.escalation_history: List[EscalationAlert] = []

    def _select_nearest_constable(self, lat: float, lon: float) -> Optional[Tuple[BeatConstable, float]]:
        eligible = [c for c in self.constables if c.status.upper() == "ON_DUTY"]
        if not eligible:
            return None
        nearest = min(eligible, key=lambda c: haversine_meters(lat, lon, c.lat, c.lon))
        dist = haversine_meters(lat, lon, nearest.lat, nearest.lon)
        return nearest, dist

    def _resolve_active(self, ambulance_id: str) -> Optional[EscalationAlert]:
        existing = self.active_escalations.pop(ambulance_id, None)
        if existing:
            existing.status = EscalationStatus.RESOLVED
            existing.resolved_at = time.time()
        return existing

    def evaluate_telemetry(
        self, telemetry: AmbulanceTelemetry, junctions: Dict[str, Junction]
    ) -> Tuple[Optional[EscalationAlert], bool, Optional[EscalationAlert]]:
        """
        Returns (active_alert, is_newly_created, resolved_alert).
        Prevents duplicate escalation alerts on repeated slow telemetry.
        """
        if telemetry.speed_kmh >= self.stall_speed_kmh:
            resolved = self._resolve_active(telemetry.ambulance_id)
            return None, False, resolved

        # Check all junctions on route that are currently FLUSH
        candidate_junction: Optional[Tuple[Junction, float]] = None
        for j_id in telemetry.route_junction_ids:
            junction = junctions.get(j_id)
            if not junction or junction.state != SignalState.FLUSH:
                continue
            dist = haversine_meters(telemetry.lat, telemetry.lon, junction.lat, junction.lon)
            if dist <= self.zone_radius_m:
                if candidate_junction is None or dist < candidate_junction[1]:
                    candidate_junction = (junction, dist)

        if candidate_junction is None:
            resolved = self._resolve_active(telemetry.ambulance_id)
            return None, False, resolved

        junction, dist_to_junction = candidate_junction
        existing = self.active_escalations.get(telemetry.ambulance_id)
        if existing and existing.junction_id == junction.id:
            # Update telemetry snapshot without emitting duplicate alert event
            existing.lat = telemetry.lat
            existing.lon = telemetry.lon
            existing.speed_kmh = telemetry.speed_kmh
            existing.distance_to_junction_m = round(dist_to_junction, 1)
            return existing, False, None

        selection = self._select_nearest_constable(telemetry.lat, telemetry.lon)
        if selection is None:
            return None, False, None
        nearest_constable, dist_to_constable = selection

        alert = EscalationAlert(
            alert_id=f"ESC-{uuid.uuid4().hex[:6].upper()}",
            ambulance_id=telemetry.ambulance_id,
            junction_id=junction.id,
            junction_name=junction.name,
            constable=nearest_constable,
            lat=telemetry.lat,
            lon=telemetry.lon,
            junction_lat=junction.lat,
            junction_lon=junction.lon,
            speed_kmh=round(telemetry.speed_kmh, 1),
            distance_to_junction_m=round(dist_to_junction, 1),
            distance_to_constable_m=round(dist_to_constable, 1),
            location_pin_radius_m=self.pin_radius_m,
            reason=(
                f"Ambulance stalled at {telemetry.speed_kmh:.1f} km/h inside active "
                f"FLUSH zone ({int(dist_to_junction)}m from {junction.name})."
            ),
            status=EscalationStatus.ACTIVE,
            notification_adapter=self.notification_adapter.name,
            real_officer_notified=False,
        )
        alert.real_officer_notified = self.notification_adapter.notify(alert)

        self.active_escalations[telemetry.ambulance_id] = alert
        self.escalation_history.append(alert)
        if len(self.escalation_history) > self.max_history:
            self.escalation_history = self.escalation_history[-self.max_history :]
        return alert, True, None

    def acknowledge(self, alert_id: str) -> Optional[EscalationAlert]:
        for alert in self.escalation_history:
            if alert.alert_id == alert_id and alert.status == EscalationStatus.ACTIVE:
                alert.status = EscalationStatus.ACKNOWLEDGED
                alert.acknowledged_at = time.time()
                return alert
        return None

    def resolve(self, alert_id: str) -> Optional[EscalationAlert]:
        for alert in self.escalation_history:
            if alert.alert_id == alert_id and alert.status != EscalationStatus.RESOLVED:
                alert.status = EscalationStatus.RESOLVED
                alert.resolved_at = time.time()
                if self.active_escalations.get(alert.ambulance_id) is alert:
                    self.active_escalations.pop(alert.ambulance_id, None)
                return alert
        return None

    def resolve_for_junction(self, junction_id: str) -> List[EscalationAlert]:
        resolved: List[EscalationAlert] = []
        for amb_id in list(self.active_escalations.keys()):
            alert = self.active_escalations[amb_id]
            if alert.junction_id == junction_id:
                res = self._resolve_active(amb_id)
                if res:
                    resolved.append(res)
        return resolved

    def reset(self):
        self.active_escalations.clear()
        self.escalation_history.clear()


# --- Module 5: Corridor Recovery Engine ---

class CorridorRecoveryEngine:
    """Module 5: Transitions cleared junctions into a 300s perpendicular compensation phase."""

    RECOVERY_DURATION_SEC = 300  # 5 minutes
    DEFAULT_BONUS_SEC = 12

    @classmethod
    def trigger_recovery(
        cls,
        junction: Junction,
        duration_sec: Optional[int] = None,
        bonus_sec: Optional[int] = None,
        trigger_source: str = "AMBULANCE_CLEARANCE",
    ):
        now = time.time()
        dur = duration_sec if duration_sec is not None else cls.RECOVERY_DURATION_SEC
        bonus = bonus_sec if bonus_sec is not None else cls.DEFAULT_BONUS_SEC
        junction.state = SignalState.RECOVERY
        junction.active_green_vector = None
        junction.flush_duration_sec = 0
        junction.flush_started_at = None
        junction.flush_ends_at = None
        junction.preempted_by = None
        junction.recovery_ends_at = now + dur
        junction.perpendicular_bonus_sec = bonus
        junction.last_trigger_source = trigger_source
        junction.command_version += 1
        junction.last_updated_at = now

    @classmethod
    def restore_normal(cls, junction: Junction, trigger_source: str = "RECOVERY_EXPIRED"):
        now = time.time()
        junction.state = SignalState.NORMAL
        junction.active_green_vector = None
        junction.flush_duration_sec = 0
        junction.flush_started_at = None
        junction.flush_ends_at = None
        junction.preempted_by = None
        junction.recovery_ends_at = None
        junction.perpendicular_bonus_sec = 0
        junction.last_trigger_source = trigger_source
        junction.command_version += 1
        junction.last_updated_at = now

    @classmethod
    def tick(
        cls,
        junctions: Dict[str, Junction],
        flush_safety_grace_sec: int = 15,
        recovery_duration_sec: Optional[int] = None,
        bonus_sec: Optional[int] = None,
    ) -> Tuple[List[Junction], List[Junction]]:
        """
        Returns (restored_to_normal, timed_out_flush_to_recovery).
        Ensures multiple junctions operate independently and fail safe if telemetry drops.
        """
        now = time.time()
        restored: List[Junction] = []
        timed_out_flush: List[Junction] = []

        for j in junctions.values():
            if j.state == SignalState.RECOVERY and j.recovery_ends_at and now >= j.recovery_ends_at:
                cls.restore_normal(j, trigger_source="RECOVERY_EXPIRED")
                restored.append(j)
            elif (
                j.state == SignalState.FLUSH
                and j.flush_ends_at
                and now >= (j.flush_ends_at + flush_safety_grace_sec)
            ):
                cls.trigger_recovery(
                    j,
                    duration_sec=recovery_duration_sec,
                    bonus_sec=bonus_sec,
                    trigger_source="FLUSH_TIMEOUT_FAILSAFE",
                )
                timed_out_flush.append(j)
        return restored, timed_out_flush


def build_ambulance_status(
    telemetry: AmbulanceTelemetry,
    junctions: Dict[str, Junction],
    stall_speed_kmh: float = 10.0,
    is_stalled: bool = False,
) -> AmbulanceStatus:
    """Enrich raw ambulance telemetry with next-junction distance & ETA."""
    next_id: Optional[str] = None
    next_name: Optional[str] = None
    dist_m: Optional[float] = None
    eta_sec: Optional[int] = None

    for j_id in telemetry.route_junction_ids:
        junction = junctions.get(j_id)
        if not junction:
            continue
        if junction.state == SignalState.RECOVERY:
            # Already cleared junction
            continue
        d = haversine_meters(telemetry.lat, telemetry.lon, junction.lat, junction.lon)
        if dist_m is None or d < dist_m:
            next_id = junction.id
            next_name = junction.name
            dist_m = d
            speed_mps = max(telemetry.speed_kmh / 3.6, 2.0)
            eta_sec = int(d / speed_mps)

    return AmbulanceStatus(
        **telemetry.model_dump(),
        next_junction_id=next_id,
        next_junction_name=next_name,
        distance_to_next_m=round(dist_m, 1) if dist_m is not None else None,
        eta_to_next_sec=eta_sec,
        is_stalled=is_stalled or telemetry.speed_kmh < stall_speed_kmh,
    )
