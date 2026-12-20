"""Adaptive Zero-Install Ambulance Green Wave API (FastAPI Backend).

IMPORTANT SAFETY NOTICE:
This software is a hackathon simulation prototype. It runs in SIMULATION_MODE
by default and must NEVER be connected directly to live public traffic signal
controllers without authorized municipal integration, safety validation, and
fail-safe hardware interlocks.
"""
import asyncio
from contextlib import asynccontextmanager
import time
from typing import Dict, List, Optional
import uuid

from fastapi import Body, FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

from config import get_settings
from console_monitor import CYAN, GREEN, RED, YELLOW, log_event
from engines import (
    ChokePointEscalationEngine,
    CorridorRecoveryEngine,
    MockGigFleetAdapter,
    MockNavigationAdapter,
    MockVMSAdapter,
    QueueFlushEngine,
    ZeroInstallAlertHub,
    build_ambulance_status,
    haversine_meters,
)
from models import (
    AcousticTriggerPayload,
    AmbulanceTelemetry,
    ApproachVector,
    BeatConstable,
    CorridorEvent,
    DataSourceType,
    DemoFlushRequest,
    EscalationAlert,
    EventCategory,
    Junction,
    ManualOverrideRequest,
    QueueCalculationRequest,
    SignalState,
)
from mqtt_bridge import SignalMQTTBridge

settings = get_settings()
START_TIME = time.time()


def create_seed_junctions() -> Dict[str, Junction]:
    """Navi Mumbai demonstration corridor seed data (clearly simulated)."""
    return {
        "JNC-01": Junction(
            id="JNC-01",
            name="Seawoods Grand Central Crossing",
            lat=19.0222,
            lon=73.0185,
            lanes=3,
            saturation_flow_vps=0.60,
            default_queue_vehicles=42,
        ),
        "JNC-02": Junction(
            id="JNC-02",
            name="Nerul LP Flyover Junction",
            lat=19.0330,
            lon=73.0195,
            lanes=3,
            saturation_flow_vps=0.55,
            default_queue_vehicles=38,
        ),
        "JNC-03": Junction(
            id="JNC-03",
            name="DY Patil Hospital Trauma Gate",
            lat=19.0425,
            lon=73.0250,
            lanes=2,
            saturation_flow_vps=0.50,
            default_queue_vehicles=28,
        ),
    }


def create_seed_constables() -> List[BeatConstable]:
    """Simulated on-duty beat constables for demonstration only."""
    return [
        BeatConstable(
            constable_id="PC-104",
            name="HC Rajesh Patil",
            badge="NM-4412",
            lat=19.0225,
            lon=73.0187,
            junction_id="JNC-01",
            status="ON_DUTY",
        ),
        BeatConstable(
            constable_id="PC-209",
            name="ASI Sunita Deshmukh",
            badge="NM-3108",
            lat=19.0332,
            lon=73.0196,
            junction_id="JNC-02",
            status="ON_DUTY",
        ),
        BeatConstable(
            constable_id="PC-315",
            name="HC Amit Jadhav",
            badge="NM-5201",
            lat=19.0428,
            lon=73.0252,
            junction_id="JNC-03",
            status="ON_DUTY",
        ),
    ]


JUNCTIONS: Dict[str, Junction] = create_seed_junctions()
CONSTABLES: List[BeatConstable] = create_seed_constables()
AMBULANCES: Dict[str, AmbulanceTelemetry] = {}
EVENT_LOG: List[CorridorEvent] = []
MAX_EVENT_LOG = 150

alert_hub = ZeroInstallAlertHub(
    adapters=[
        MockNavigationAdapter(
            google_maps_key=settings.google_maps_api_key,
            mappls_key=settings.mappls_api_key,
        ),
        MockGigFleetAdapter(
            swiggy_webhook=settings.swiggy_fleet_webhook_url,
            zomato_webhook=settings.zomato_fleet_webhook_url,
        ),
        MockVMSAdapter(),
    ]
)

escalation_engine = ChokePointEscalationEngine(
    constables=CONSTABLES,
    stall_speed_kmh=settings.stall_speed_threshold_kmh,
    zone_radius_m=settings.escalation_zone_radius_m,
    pin_radius_m=settings.escalation_pin_radius_m,
)

mqtt_bridge = SignalMQTTBridge(
    broker=settings.mqtt_broker,
    port=settings.mqtt_port,
    topic_prefix=settings.mqtt_topic_prefix,
    enabled=settings.mqtt_enabled,
    keepalive_sec=settings.mqtt_keepalive_sec,
    is_simulation=settings.simulation_mode,
)


def _new_event_id(prefix: str = "EVT") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"


async def record_event(
    category: EventCategory,
    title: str,
    message: str,
    severity: str = "INFO",
    junction_id: Optional[str] = None,
    ambulance_id: Optional[str] = None,
    source: str = "SYSTEM",
    metadata: Optional[dict] = None,
) -> CorridorEvent:
    event = CorridorEvent(
        event_id=_new_event_id("EVT"),
        category=category,
        severity=severity,
        title=title,
        message=message,
        junction_id=junction_id,
        ambulance_id=ambulance_id,
        source=source,
        metadata=metadata or {},
    )
    EVENT_LOG.append(event)
    if len(EVENT_LOG) > MAX_EVENT_LOG:
        del EVENT_LOG[:-MAX_EVENT_LOG]
    await ws_manager.broadcast("CORRIDOR_EVENT", event.model_dump())
    return event


def build_state_snapshot() -> dict:
    ambulance_statuses = [
        build_ambulance_status(
            amb,
            JUNCTIONS,
            stall_speed_kmh=settings.stall_speed_threshold_kmh,
            is_stalled=(amb.ambulance_id in escalation_engine.active_escalations),
        ).model_dump()
        for amb in AMBULANCES.values()
    ]
    active_corridors = sum(1 for j in JUNCTIONS.values() if j.state == SignalState.FLUSH)
    recovery_junctions = sum(1 for j in JUNCTIONS.values() if j.state == SignalState.RECOVERY)

    return {
        "server_time": time.time(),
        "uptime_sec": round(time.time() - START_TIME, 1),
        "simulation_mode": settings.simulation_mode,
        "safety_notice": (
            "Prototype simulation mode active. Does NOT control real traffic signals "
            "or contact real police/emergency services."
        ),
        "mqtt": mqtt_bridge.get_status(),
        "junctions": [j.model_dump() for j in JUNCTIONS.values()],
        "constables": [c.model_dump() for c in CONSTABLES],
        "ambulances": ambulance_statuses,
        "active_escalations": [a.model_dump() for a in escalation_engine.active_escalations.values()],
        "escalation_history": [a.model_dump() for a in escalation_engine.escalation_history[-25:]],
        "recent_zero_install_alerts": [a.model_dump() for a in alert_hub.alert_log[-25:]],
        "recent_events": [e.model_dump() for e in EVENT_LOG[-50:]],
        "metrics": {
            "active_ambulances": len(AMBULANCES),
            "active_emergency_corridors": active_corridors,
            "recovery_junctions": recovery_junctions,
            "total_junctions": len(JUNCTIONS),
            "normal_junctions": len(JUNCTIONS) - active_corridors - recovery_junctions,
            "active_escalations": len(escalation_engine.active_escalations),
            "total_escalations": len(escalation_engine.escalation_history),
            "total_zero_install_alerts": len(alert_hub.alert_log),
            "total_events": len(EVENT_LOG),
        },
        "config": {
            "siren_confidence_threshold": settings.siren_confidence_threshold,
            "stall_speed_threshold_kmh": settings.stall_speed_threshold_kmh,
            "flush_trigger_min_m": settings.flush_trigger_min_m,
            "flush_trigger_max_m": settings.flush_trigger_max_m,
            "clearance_radius_m": settings.clearance_radius_m,
            "escalation_zone_radius_m": settings.escalation_zone_radius_m,
            "escalation_pin_radius_m": settings.escalation_pin_radius_m,
            "recovery_duration_sec": settings.recovery_duration_sec,
            "perpendicular_bonus_sec": settings.perpendicular_bonus_sec,
            "min_flush_sec": settings.min_flush_sec,
            "max_flush_sec": settings.max_flush_sec,
        },
    }


# --- WebSocket Connection Manager for Command Dashboard ---
class DashboardManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.active_connections.append(ws)
        try:
            await ws.send_json({"event": "INITIAL_STATE", "data": build_state_snapshot()})
        except Exception:
            self.disconnect(ws)

    def disconnect(self, ws: WebSocket):
        if ws in self.active_connections:
            self.active_connections.remove(ws)

    async def broadcast(self, event_type: str, data: dict):
        message = {"event": event_type, "data": data}
        for conn in list(self.active_connections):
            try:
                await conn.send_json(message)
            except Exception:
                self.disconnect(conn)


ws_manager = DashboardManager()


async def activate_flush(
    junction: Junction,
    vector: ApproachVector,
    queue_vehicles: int,
    data_source: DataSourceType,
    ambulance_id: str,
    trigger_source: str,
    eta_sec: Optional[int] = None,
    override_duration_sec: Optional[int] = None,
    allow_conflict_override: bool = False,
    startup_lost_time_sec: Optional[float] = None,
) -> dict:
    """Shared Module 2 + Module 3 preemption pipeline with conflict protection."""
    now = time.time()

    # Conflict guard: prevent competing approach vectors from flipping an active green
    if (
        not allow_conflict_override
        and junction.state == SignalState.FLUSH
        and junction.active_green_vector is not None
        and junction.active_green_vector != vector
    ):
        msg = (
            f"Deferred conflicting {vector.value} preemption at {junction.id}; "
            f"active {junction.active_green_vector.value} green held for {junction.preempted_by or 'active corridor'}."
        )
        await record_event(
            EventCategory.PREEMPTION_CONFLICT,
            f"Conflict Guarded at {junction.id}",
            msg,
            severity="WARNING",
            junction_id=junction.id,
            ambulance_id=ambulance_id,
            source=trigger_source,
        )
        return {
            "status": "CONFLICT_DEFERRED",
            "reason": msg,
            "junction": junction.model_dump(),
        }

    lost_time = (
        startup_lost_time_sec
        if startup_lost_time_sec is not None
        else settings.default_startup_lost_time_sec
    )
    breakdown = QueueFlushEngine.calculate_breakdown(
        queue_vehicles=queue_vehicles,
        lanes=junction.lanes,
        saturation_flow_vps=junction.saturation_flow_vps,
        startup_lost_time_sec=lost_time,
        min_sec=settings.min_flush_sec,
        max_sec=settings.max_flush_sec,
        data_source=data_source,
    )
    flush_sec = (
        max(settings.min_flush_sec, min(settings.max_flush_sec, override_duration_sec))
        if override_duration_sec is not None
        else breakdown.flush_duration_sec
    )

    event_id = _new_event_id("FLS")
    junction.state = SignalState.FLUSH
    junction.active_green_vector = vector
    junction.queue_density_vehicles = queue_vehicles
    junction.queue_data_source = data_source
    junction.flush_duration_sec = flush_sec
    junction.flush_started_at = now
    junction.flush_ends_at = now + flush_sec
    junction.recovery_ends_at = None
    junction.perpendicular_bonus_sec = 0
    junction.preempted_by = ambulance_id
    junction.last_trigger_source = trigger_source
    junction.last_event_id = event_id
    junction.command_version += 1
    junction.last_updated_at = now

    mqtt_result = mqtt_bridge.publish_signal_command(junction)
    effective_eta = eta_sec if eta_sec is not None else flush_sec
    alert_record = alert_hub.broadcast_corridor_alert(ambulance_id, junction, effective_eta)

    await ws_manager.broadcast("SIGNAL_STATE_CHANGED", junction.model_dump())
    await record_event(
        EventCategory.EMERGENCY_PREEMPTION,
        f"FLUSH Activated at {junction.id}",
        (
            f"{junction.name}: {vector.value} green for {flush_sec}s "
            f"(queue={queue_vehicles} [{data_source.value}], trigger={trigger_source})."
        ),
        severity="CRITICAL",
        junction_id=junction.id,
        ambulance_id=ambulance_id,
        source=trigger_source,
        metadata={
            "flush_breakdown": breakdown.model_dump(),
            "mqtt_published_live": mqtt_result["published_live"],
        },
    )

    if alert_record:
        await ws_manager.broadcast("ZERO_INSTALL_ALERT", alert_record.model_dump())
        await record_event(
            EventCategory.ZERO_INSTALL_ALERT,
            f"Corridor Alerts Dispatched ({junction.id})",
            f"Simulated Navigation, Gig-Fleet, and VMS alerts queued (ETA {effective_eta}s).",
            severity="INFO",
            junction_id=junction.id,
            ambulance_id=ambulance_id,
            source="ZERO_INSTALL_ALERT_HUB",
            metadata={"alert_id": alert_record.alert_id, "is_simulated": True},
        )

    return {
        "status": "PREEMPTED",
        "event_id": event_id,
        "flush_seconds": flush_sec,
        "flush_breakdown": breakdown.model_dump(),
        "mqtt": mqtt_result,
        "alert": alert_record.model_dump() if alert_record else None,
        "junction": junction.model_dump(),
    }


async def process_acoustic_trigger(payload: AcousticTriggerPayload) -> dict:
    """Shared handler invoked by BOTH HTTP webhook and MQTT acoustic subscriber."""
    junction = JUNCTIONS.get(payload.junction_id)
    if not junction:
        return {"status": "ERROR", "reason": f"Unknown junction_id: {payload.junction_id}"}

    if not payload.doppler_approaching:
        await record_event(
            EventCategory.ACOUSTIC_IGNORED,
            f"Acoustic Ignored ({junction.id})",
            f"Node {payload.node_id} detected receding siren (Doppler=False). No preemption.",
            severity="INFO",
            junction_id=junction.id,
            source=payload.source,
        )
        return {"status": "IGNORED", "reason": "Siren receding (doppler_approaching=False)"}

    if payload.confidence < settings.siren_confidence_threshold:
        await record_event(
            EventCategory.ACOUSTIC_IGNORED,
            f"Low-Confidence Siren ({junction.id})",
            (
                f"Node {payload.node_id} confidence {payload.confidence:.2f} below "
                f"threshold {settings.siren_confidence_threshold:.2f}."
            ),
            severity="WARNING",
            junction_id=junction.id,
            source=payload.source,
        )
        return {
            "status": "IGNORED",
            "reason": (
                f"Confidence {payload.confidence:.2f} below threshold "
                f"{settings.siren_confidence_threshold:.2f}"
            ),
        }

    await record_event(
        EventCategory.ACOUSTIC_DETECTED,
        f"Doppler Siren Detected ({junction.id})",
        (
            f"Node {payload.node_id} approaching {payload.approach_vector.value} "
            f"(conf={payload.confidence:.2f}, queue={payload.queue_density_vehicles})."
        ),
        severity="WARNING",
        junction_id=junction.id,
        ambulance_id=f"ACOUSTIC-{payload.node_id}",
        source=payload.source,
    )

    log_event(
        "ACOUSTIC TRIGGER",
        f"Processing {junction.id} ({payload.source})",
        {
            "Node": payload.node_id,
            "Vector": payload.approach_vector.value,
            "Confidence": f"{payload.confidence:.2f}",
            "QueueEst": payload.queue_density_vehicles,
        },
        CYAN,
    )

    return await activate_flush(
        junction=junction,
        vector=payload.approach_vector,
        queue_vehicles=payload.queue_density_vehicles,
        data_source=DataSourceType.ACOUSTIC_EDGE,
        ambulance_id=f"ACOUSTIC-{payload.node_id}",
        trigger_source=payload.source,
    )


async def handle_hardware_status(junction_id: str, data: dict):
    junction = JUNCTIONS.get(junction_id)
    if not junction:
        return
    junction.last_hw_ack_at = time.time()
    junction.last_hw_mode = str(data.get("mode", junction.state.value))
    await ws_manager.broadcast("SIGNAL_STATE_CHANGED", junction.model_dump())


async def handle_mqtt_status_change(status: dict):
    await ws_manager.broadcast("MQTT_STATUS", status)
    await record_event(
        EventCategory.MQTT_STATUS,
        "MQTT Connected" if status.get("connected") else "MQTT Disconnected",
        (
            f"Broker {status.get('broker')}:{status.get('port')} "
            f"({'LIVE' if status.get('connected') else status.get('last_error') or 'offline'})"
        ),
        severity="SUCCESS" if status.get("connected") else "WARNING",
        source="MQTT_BRIDGE",
    )


async def resolve_junction_escalations(junction_id: str):
    resolved_list = escalation_engine.resolve_for_junction(junction_id)
    for resolved in resolved_list:
        await ws_manager.broadcast("ESCALATION_UPDATED", resolved.model_dump())
        await record_event(
            EventCategory.ESCALATION_RESOLVED,
            f"Escalation Resolved ({junction_id})",
            f"Alert {resolved.alert_id} resolved after corridor state change.",
            severity="SUCCESS",
            junction_id=junction_id,
            ambulance_id=resolved.ambulance_id,
            source="CHOKE_POINT_ENGINE",
        )


# --- Background Task: Corridor Recovery & Safety Fail-Safe Loop ---
async def recovery_worker():
    while True:
        restored, timed_out_flush = CorridorRecoveryEngine.tick(
            JUNCTIONS,
            flush_safety_grace_sec=settings.flush_safety_grace_sec,
            recovery_duration_sec=settings.recovery_duration_sec,
            bonus_sec=settings.perpendicular_bonus_sec,
        )

        for j in timed_out_flush:
            j.last_event_id = _new_event_id("REC")
            mqtt_bridge.publish_signal_command(j)
            await resolve_junction_escalations(j.id)
            await ws_manager.broadcast("SIGNAL_STATE_CHANGED", j.model_dump())
            await record_event(
                EventCategory.RECOVERY_INITIATED,
                f"Fail-Safe Recovery ({j.id})",
                (
                    f"FLUSH window elapsed without pass-through. Entered {settings.recovery_duration_sec}s "
                    f"RECOVERY (+{j.perpendicular_bonus_sec}s perpendicular bonus)."
                ),
                severity="WARNING",
                junction_id=j.id,
                source="RECOVERY_FAILSAFE",
            )

        for j in restored:
            j.last_event_id = _new_event_id("NRM")
            mqtt_bridge.publish_signal_command(j)
            await ws_manager.broadcast("SIGNAL_STATE_CHANGED", j.model_dump())
            await record_event(
                EventCategory.SYSTEM_RESTORED,
                f"NORMAL Restored ({j.id})",
                f"{j.name} completed recovery compensation and returned to NORMAL cycle.",
                severity="SUCCESS",
                junction_id=j.id,
                source="RECOVERY_ENGINE",
            )
            log_event(
                "RECOVERY COMPLETE",
                f"{j.id} Restored to NORMAL",
                {"Junction": j.name},
                GREEN,
            )

        await asyncio.sleep(1.0)


@asynccontextmanager
async def lifespan(app: FastAPI):
    loop = asyncio.get_running_loop()
    mqtt_bridge.start(
        loop=loop,
        on_acoustic_event=process_acoustic_trigger,
        on_hardware_status=handle_hardware_status,
        on_status_change=handle_mqtt_status_change,
    )
    task = asyncio.create_task(recovery_worker())
    log_event(
        "GREEN WAVE START",
        "Control Room API Ready",
        {
            "Port": settings.port,
            "SimulationMode": settings.simulation_mode,
            "MQTT": f"{settings.mqtt_broker}:{settings.mqtt_port}",
            "RecoverySec": settings.recovery_duration_sec,
        },
        GREEN,
    )
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        mqtt_bridge.stop()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "Hackathon Proof-of-Concept API for the Adaptive Zero-Install Ambulance Green Wave "
        "System (IIT Madras Road Safety Innovation Challenge 2027). Runs in simulation mode."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- Health & Diagnostics ---
@app.get("/api/v1/health")
async def health_check():
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
        "simulation_mode": settings.simulation_mode,
        "uptime_sec": round(time.time() - START_TIME, 1),
        "mqtt_connected": mqtt_bridge.connected,
        "ws_clients": len(ws_manager.active_connections),
    }


@app.get("/api/v1/mqtt/status")
async def get_mqtt_status():
    return mqtt_bridge.get_status()


@app.post("/api/v1/mqtt/reconnect")
async def reconnect_mqtt():
    status = mqtt_bridge.reconnect()
    await ws_manager.broadcast("MQTT_STATUS", status)
    return status


# --- 1. Acoustic Node Webhook (Edge ESP32 / RPi Siren Detection) ---
@app.post("/api/v1/triggers/acoustic")
async def acoustic_trigger(payload: AcousticTriggerPayload):
    if payload.junction_id not in JUNCTIONS:
        raise HTTPException(status_code=404, detail=f"Junction '{payload.junction_id}' not found")
    return await process_acoustic_trigger(payload)


# --- 2. Ambulance PWA / GPS Telemetry Ingestion ---
@app.post("/api/v1/telemetry/ambulance")
async def ingest_ambulance_telemetry(telemetry: AmbulanceTelemetry):
    AMBULANCES[telemetry.ambulance_id] = telemetry

    # Module 4: Check for Choke-Point Stall (< 10 km/h inside active FLUSH zone)
    escalation, is_new_escalation, resolved_escalation = escalation_engine.evaluate_telemetry(
        telemetry, JUNCTIONS
    )
    if resolved_escalation:
        await ws_manager.broadcast("ESCALATION_UPDATED", resolved_escalation.model_dump())
        await record_event(
            EventCategory.ESCALATION_RESOLVED,
            f"Ambulance Moving Again ({resolved_escalation.junction_id})",
            (
                f"{telemetry.ambulance_id} cleared stall alert {resolved_escalation.alert_id} "
                f"(speed {telemetry.speed_kmh:.1f} km/h)."
            ),
            severity="SUCCESS",
            junction_id=resolved_escalation.junction_id,
            ambulance_id=telemetry.ambulance_id,
            source="CHOKE_POINT_ENGINE",
        )

    if escalation and is_new_escalation:
        await ws_manager.broadcast("CONSTABLE_ESCALATION", escalation.model_dump())
        await record_event(
            EventCategory.CONSTABLE_ESCALATION,
            f"Choke-Point Stall at {escalation.junction_id}",
            (
                f"{escalation.reason} Nearest simulated constable: "
                f"{escalation.constable.name} ({escalation.constable.badge}, "
                f"{int(escalation.distance_to_constable_m)}m away). "
                "No real officer contacted in demo mode."
            ),
            severity="CRITICAL",
            junction_id=escalation.junction_id,
            ambulance_id=telemetry.ambulance_id,
            source="CHOKE_POINT_ENGINE",
            metadata={
                "alert_id": escalation.alert_id,
                "location_pin_radius_m": escalation.location_pin_radius_m,
                "real_officer_notified": False,
            },
        )
        log_event(
            "STALL ESCALATION",
            f"{escalation.junction_id} - {escalation.alert_id}",
            {
                "Ambulance": telemetry.ambulance_id,
                "Speed": f"{telemetry.speed_kmh:.1f} km/h",
                "Constable": f"{escalation.constable.name} (SIM)",
                "PinRadius": f"{int(escalation.location_pin_radius_m)}m",
            },
            RED,
        )

    actions_taken: List[dict] = []

    # Evaluate upcoming route junctions for Preemption or Clearance -> Recovery
    for j_id in telemetry.route_junction_ids:
        junction = JUNCTIONS.get(j_id)
        if not junction:
            continue

        dist_m = haversine_meters(telemetry.lat, telemetry.lon, junction.lat, junction.lon)
        speed_mps = max(telemetry.speed_kmh / 3.6, 2.0)
        eta_sec = int(dist_m / speed_mps)

        # Trigger Flush if ambulance is within [40m, 750m] upstream and siren is active
        if (
            settings.flush_trigger_min_m < dist_m <= settings.flush_trigger_max_m
            and junction.state == SignalState.NORMAL
            and telemetry.siren_active
        ):
            await record_event(
                EventCategory.GPS_DETECTED,
                f"Ambulance Approaching {junction.id}",
                (
                    f"{telemetry.ambulance_id} detected {int(dist_m)}m away "
                    f"({telemetry.speed_kmh:.1f} km/h, ETA ~{eta_sec}s, heading {telemetry.heading.value})."
                ),
                severity="WARNING",
                junction_id=junction.id,
                ambulance_id=telemetry.ambulance_id,
                source="GPS_TELEMETRY",
            )
            queue_est = (
                telemetry.queue_density_vehicles
                if telemetry.queue_density_vehicles is not None
                else junction.default_queue_vehicles
            )
            source_type = (
                DataSourceType.MANUAL_INPUT
                if telemetry.queue_density_vehicles is not None
                else DataSourceType.SIMULATED
            )
            flush_result = await activate_flush(
                junction=junction,
                vector=telemetry.heading,
                queue_vehicles=queue_est,
                data_source=source_type,
                ambulance_id=telemetry.ambulance_id,
                trigger_source="GPS_TELEMETRY",
                eta_sec=eta_sec,
            )
            actions_taken.append({"junction_id": j_id, "action": flush_result["status"]})

        # Module 5: Ambulance cleared intersection (<= 25m) -> Start 300s Recovery
        elif dist_m <= settings.clearance_radius_m and junction.state == SignalState.FLUSH:
            CorridorRecoveryEngine.trigger_recovery(
                junction,
                duration_sec=settings.recovery_duration_sec,
                bonus_sec=settings.perpendicular_bonus_sec,
                trigger_source="AMBULANCE_CLEARANCE",
            )
            junction.last_event_id = _new_event_id("REC")
            mqtt_bridge.publish_signal_command(junction)
            await resolve_junction_escalations(junction.id)
            await ws_manager.broadcast("SIGNAL_STATE_CHANGED", junction.model_dump())

            await record_event(
                EventCategory.JUNCTION_CLEARANCE,
                f"Junction Cleared ({junction.id})",
                f"{telemetry.ambulance_id} passed within {int(dist_m)}m of {junction.name}.",
                severity="SUCCESS",
                junction_id=junction.id,
                ambulance_id=telemetry.ambulance_id,
                source="GPS_TELEMETRY",
            )
            await record_event(
                EventCategory.RECOVERY_INITIATED,
                f"Recovery Started ({junction.id})",
                (
                    f"{settings.recovery_duration_sec}s RECOVERY active: "
                    f"+{junction.perpendicular_bonus_sec}s bonus green for perpendicular traffic."
                ),
                severity="INFO",
                junction_id=junction.id,
                ambulance_id=telemetry.ambulance_id,
                source="RECOVERY_ENGINE",
            )
            log_event(
                "RECOVERY STARTED",
                f"{junction.id} Cleared by {telemetry.ambulance_id}",
                {
                    "Distance": f"{dist_m:.1f}m",
                    "Duration": f"{settings.recovery_duration_sec}s",
                    "CrossBonus": f"+{junction.perpendicular_bonus_sec}s",
                },
                YELLOW,
            )
            actions_taken.append({"junction_id": j_id, "action": "RECOVERY_STARTED"})

    status = build_ambulance_status(
        telemetry,
        JUNCTIONS,
        stall_speed_kmh=settings.stall_speed_threshold_kmh,
        is_stalled=(escalation is not None),
    )
    await ws_manager.broadcast("AMBULANCE_POSITION", status.model_dump())

    return {
        "status": "OK",
        "ambulance": status.model_dump(),
        "actions": actions_taken,
        "active_escalation": escalation.model_dump() if escalation else None,
        "escalation_is_new": is_new_escalation,
    }


# --- 3. ICCC Control Room Manual Override ---
@app.post("/api/v1/iccc/override/{junction_id}")
async def iccc_manual_override(
    junction_id: str,
    state: Optional[SignalState] = Query(default=None),
    vector: ApproachVector = Query(default=ApproachVector.NORTH),
    body: Optional[ManualOverrideRequest] = Body(default=None),
):
    junction = JUNCTIONS.get(junction_id)
    if not junction:
        raise HTTPException(status_code=404, detail=f"Junction '{junction_id}' not found")

    target_state = body.state if body else state
    if target_state is None:
        raise HTTPException(
            status_code=422,
            detail="Provide 'state' either as a query parameter or in the JSON body.",
        )
    target_vector = body.vector if body else vector
    operator_id = body.operator_id if body else "ICCC-DEMO-OPERATOR"
    reason = body.reason if body else "Manual operator override"

    if target_state == SignalState.RECOVERY:
        CorridorRecoveryEngine.trigger_recovery(
            junction,
            duration_sec=settings.recovery_duration_sec,
            bonus_sec=settings.perpendicular_bonus_sec,
            trigger_source=f"MANUAL:{operator_id}",
        )
        junction.last_event_id = _new_event_id("OVR")
        mqtt_bridge.publish_signal_command(junction)
        await resolve_junction_escalations(junction.id)
        await ws_manager.broadcast("SIGNAL_STATE_CHANGED", junction.model_dump())
        await record_event(
            EventCategory.RECOVERY_INITIATED,
            f"Manual RECOVERY ({junction.id})",
            f"Triggered by {operator_id}. {reason}",
            severity="WARNING",
            junction_id=junction.id,
            source=f"MANUAL:{operator_id}",
        )
    elif target_state == SignalState.FLUSH:
        queue_val = (
            body.queue_density_vehicles
            if (body and body.queue_density_vehicles is not None)
            else junction.default_queue_vehicles
        )
        override_dur = body.flush_duration_sec if body else None
        await activate_flush(
            junction=junction,
            vector=target_vector,
            queue_vehicles=queue_val,
            data_source=DataSourceType.MANUAL_INPUT,
            ambulance_id=operator_id,
            trigger_source=f"MANUAL:{operator_id}",
            override_duration_sec=override_dur,
            allow_conflict_override=True,
        )
    else:
        CorridorRecoveryEngine.restore_normal(junction, trigger_source=f"MANUAL:{operator_id}")
        junction.last_event_id = _new_event_id("OVR")
        mqtt_bridge.publish_signal_command(junction)
        await resolve_junction_escalations(junction.id)
        await ws_manager.broadcast("SIGNAL_STATE_CHANGED", junction.model_dump())
        await record_event(
            EventCategory.MANUAL_OVERRIDE,
            f"Manual NORMAL ({junction.id})",
            f"Restored to NORMAL by {operator_id}. {reason}",
            severity="INFO",
            junction_id=junction.id,
            source=f"MANUAL:{operator_id}",
        )

    return junction.model_dump()


# --- 4. Supporting REST Endpoints for Modules 2, 3, 4 & Demo Controls ---
@app.post("/api/v1/queue/calculate")
async def calculate_queue_flush(req: QueueCalculationRequest):
    return QueueFlushEngine.calculate_breakdown(
        queue_vehicles=req.queue_vehicles,
        lanes=req.lanes,
        saturation_flow_vps=req.saturation_flow_vps,
        startup_lost_time_sec=req.startup_lost_time_sec,
        min_sec=settings.min_flush_sec,
        max_sec=settings.max_flush_sec,
        data_source=req.data_source,
    ).model_dump()


@app.post("/api/v1/demo/flush/{junction_id}")
async def demo_flush_junction(junction_id: str, req: DemoFlushRequest = Body(default=DemoFlushRequest())):
    junction = JUNCTIONS.get(junction_id)
    if not junction:
        raise HTTPException(status_code=404, detail=f"Junction '{junction_id}' not found")
    return await activate_flush(
        junction=junction,
        vector=req.vector,
        queue_vehicles=req.queue_vehicles,
        data_source=DataSourceType.MANUAL_INPUT,
        ambulance_id="DEMO-OPERATOR",
        trigger_source="DEMO_FLUSH_PANEL",
        allow_conflict_override=True,
        startup_lost_time_sec=req.startup_lost_time_sec,
    )


@app.get("/api/v1/junctions")
async def list_junctions():
    return [j.model_dump() for j in JUNCTIONS.values()]


@app.get("/api/v1/ambulances")
async def list_ambulances():
    return [
        build_ambulance_status(
            amb,
            JUNCTIONS,
            stall_speed_kmh=settings.stall_speed_threshold_kmh,
            is_stalled=(amb.ambulance_id in escalation_engine.active_escalations),
        ).model_dump()
        for amb in AMBULANCES.values()
    ]


@app.get("/api/v1/escalations")
async def list_escalations():
    return {
        "active": [a.model_dump() for a in escalation_engine.active_escalations.values()],
        "history": [a.model_dump() for a in escalation_engine.escalation_history[-50:]],
    }


@app.post("/api/v1/escalations/{alert_id}/acknowledge")
async def acknowledge_escalation(alert_id: str):
    alert: Optional[EscalationAlert] = escalation_engine.acknowledge(alert_id)
    if not alert:
        raise HTTPException(status_code=404, detail=f"Active escalation '{alert_id}' not found")
    await ws_manager.broadcast("ESCALATION_UPDATED", alert.model_dump())
    await record_event(
        EventCategory.ESCALATION_ACKNOWLEDGED,
        f"Escalation Acknowledged ({alert.junction_id})",
        f"Operator acknowledged simulated escalation {alert.alert_id}.",
        severity="WARNING",
        junction_id=alert.junction_id,
        ambulance_id=alert.ambulance_id,
        source="ICCC_OPERATOR",
    )
    return alert.model_dump()


@app.post("/api/v1/escalations/{alert_id}/resolve")
async def resolve_escalation(alert_id: str):
    alert: Optional[EscalationAlert] = escalation_engine.resolve(alert_id)
    if not alert:
        raise HTTPException(status_code=404, detail=f"Escalation '{alert_id}' not found")
    await ws_manager.broadcast("ESCALATION_UPDATED", alert.model_dump())
    await record_event(
        EventCategory.ESCALATION_RESOLVED,
        f"Escalation Resolved ({alert.junction_id})",
        f"Operator marked escalation {alert.alert_id} resolved.",
        severity="SUCCESS",
        junction_id=alert.junction_id,
        ambulance_id=alert.ambulance_id,
        source="ICCC_OPERATOR",
    )
    return alert.model_dump()


@app.get("/api/v1/alerts")
async def list_zero_install_alerts():
    return [a.model_dump() for a in alert_hub.alert_log[-50:]]


@app.get("/api/v1/events")
async def list_events():
    return [e.model_dump() for e in EVENT_LOG[-100:]]


@app.post("/api/v1/demo/reset")
async def reset_demo_state():
    """Reset all junctions, ambulances, alerts, escalations, and events for a clean demo."""
    fresh = create_seed_junctions()
    JUNCTIONS.clear()
    JUNCTIONS.update(fresh)
    AMBULANCES.clear()
    alert_hub.reset()
    escalation_engine.reset()
    EVENT_LOG.clear()

    for j in JUNCTIONS.values():
        j.last_event_id = _new_event_id("RST")
        mqtt_bridge.publish_signal_command(j)

    await record_event(
        EventCategory.DEMO_RESET,
        "Corridor Reset to NORMAL",
        "All junctions, ambulances, alerts, and escalation logs cleared for fresh demo run.",
        severity="INFO",
        source="DEMO_RESET",
    )
    snapshot = build_state_snapshot()
    await ws_manager.broadcast("INITIAL_STATE", snapshot)
    return {"status": "RESET_OK", "state": snapshot}


# --- 5. Dashboard State Snapshot & Live WebSocket ---
@app.get("/api/v1/state")
async def get_system_state():
    return build_state_snapshot()


@app.websocket("/ws/dashboard")
async def dashboard_ws(websocket: WebSocket):
    await ws_manager.connect(websocket)
    try:
        while True:
            msg = await websocket.receive_text()
            if msg.strip().lower() == "ping":
                await websocket.send_json({"event": "PONG", "data": {"server_time": time.time()}})
            elif msg.strip().lower() == "sync":
                await websocket.send_json({"event": "INITIAL_STATE", "data": build_state_snapshot()})
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
    except Exception:
        ws_manager.disconnect(websocket)


if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host=settings.host,
        port=settings.port,
        reload=False,
    )
