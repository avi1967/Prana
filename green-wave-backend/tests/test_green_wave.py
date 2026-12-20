"""Automated test suite for the Green Wave 5-module backend.

Covers:
- Haversine distance calculation
- Dynamic queue-flush calculation & 15-90s clamping
- Acoustic trigger (valid, low-confidence, receding, unknown junction)
- Conflicting preemption vector protection
- GPS-based preemption (40-750m window, siren on/off)
- Choke-point escalation (<10 km/h inside FLUSH zone), dedup, ack, resolve
- Recovery initiation (<=25m pass-through), 300s timer, +12s cross bonus
- Recovery automatic expiration & flush fail-safe timeout
- Independent multi-junction operation
- MQTT payload compatibility & JSON schema validation
- Wokwi diagram.json validity
- API validation errors (invalid coords, speed, confidence)
- WebSocket INITIAL_STATE sync & live event broadcasting
"""
import json
import os
from pathlib import Path
import sys
import time

# Disable external MQTT during unit/integration tests for deterministic offline execution
os.environ["MQTT_ENABLED"] = "false"

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402
import pytest  # noqa: E402

import main  # noqa: E402
from engines import (  # noqa: E402
    ChokePointEscalationEngine,
    CorridorRecoveryEngine,
    QueueFlushEngine,
    ZeroInstallAlertHub,
    haversine_meters,
)
from models import (  # noqa: E402
    AcousticTriggerPayload,
    AmbulanceTelemetry,
    ApproachVector,
    BeatConstable,
    DataSourceType,
    EscalationStatus,
    Junction,
    SignalState,
)
from mqtt_bridge import SignalMQTTBridge, build_command_payload  # noqa: E402


@pytest.fixture
def client():
    with TestClient(main.app) as c:
        c.post("/api/v1/demo/reset")
        yield c


# --- 1. Pure Engine Tests ---

def test_haversine_distance_accuracy():
    # Identical points -> 0m
    assert haversine_meters(19.0222, 73.0185, 19.0222, 73.0185) == pytest.approx(0.0, abs=0.01)
    # JNC-01 to JNC-02 (~1.2 km north along Navi Mumbai corridor)
    dist = haversine_meters(19.0222, 73.0185, 19.0330, 73.0195)
    assert 1150 < dist < 1250


def test_queue_flush_calculation_and_clamping():
    # Lower clamp: empty queue -> 15s minimum
    low = QueueFlushEngine.calculate_breakdown(0, lanes=3, saturation_flow_vps=0.6)
    assert low.flush_duration_sec == 15
    assert low.was_clamped is True

    # Mid range: 42 vehicles / (3 * 0.6) + 4 = 27.33 -> 28s
    mid = QueueFlushEngine.calculate_breakdown(
        42, lanes=3, saturation_flow_vps=0.6, startup_lost_time_sec=4.0, data_source=DataSourceType.ACOUSTIC_EDGE
    )
    assert mid.effective_flow_vps == pytest.approx(1.8, abs=0.01)
    assert mid.flush_duration_sec == 28
    assert mid.was_clamped is False
    assert mid.is_simulated is True

    # Upper clamp: huge backlog -> 90s maximum
    high = QueueFlushEngine.calculate_breakdown(500, lanes=2, saturation_flow_vps=0.5)
    assert high.flush_duration_sec == 90
    assert high.was_clamped is True


def test_zero_install_alert_hub_deduplication_and_adapters():
    hub = ZeroInstallAlertHub(dedup_window_sec=10.0)
    j = main.create_seed_junctions()["JNC-01"]
    first = hub.broadcast_corridor_alert("AMB-1", j, 30)
    assert first is not None
    assert first.is_simulated is True
    assert set(first.channels.keys()) == {"navigation_apis", "gig_fleet_sdks", "roadside_vms_hardware"}
    for ch in first.channels.values():
        assert ch.mode == "SIMULATED_ADAPTER"

    # Immediate duplicate suppressed
    second = hub.broadcast_corridor_alert("AMB-1", j, 28)
    assert second is None

    # Different junction allowed
    j2 = main.create_seed_junctions()["JNC-02"]
    third = hub.broadcast_corridor_alert("AMB-1", j2, 60)
    assert third is not None


def test_recovery_initiation_and_expiration():
    j1 = Junction(id="JNC-01", name="Test 1", lat=19.0222, lon=73.0185, state=SignalState.FLUSH)
    j2 = Junction(id="JNC-02", name="Test 2", lat=19.0330, lon=73.0195, state=SignalState.NORMAL)
    junctions = {"JNC-01": j1, "JNC-02": j2}

    CorridorRecoveryEngine.trigger_recovery(j1)
    assert j1.state == SignalState.RECOVERY
    assert j1.perpendicular_bonus_sec == 12
    assert j1.recovery_ends_at is not None
    assert j2.state == SignalState.NORMAL  # Independent junction unaffected

    # Not expired yet
    restored, timed_out = CorridorRecoveryEngine.tick(junctions)
    assert restored == []
    assert timed_out == []

    # Force expiry
    j1.recovery_ends_at = time.time() - 1.0
    restored, _ = CorridorRecoveryEngine.tick(junctions)
    assert [j.id for j in restored] == ["JNC-01"]
    assert j1.state == SignalState.NORMAL
    assert j1.perpendicular_bonus_sec == 0


def test_flush_safety_timeout_enters_recovery():
    j1 = Junction(
        id="JNC-01",
        name="Test 1",
        lat=19.0222,
        lon=73.0185,
        state=SignalState.FLUSH,
        active_green_vector=ApproachVector.NORTH,
        flush_duration_sec=20,
        flush_ends_at=time.time() - 20.0,
    )
    restored, timed_out = CorridorRecoveryEngine.tick({"JNC-01": j1}, flush_safety_grace_sec=10)
    assert restored == []
    assert [j.id for j in timed_out] == ["JNC-01"]
    assert j1.state == SignalState.RECOVERY


def test_choke_point_escalation_dedup_and_empty_constables():
    constable = BeatConstable(
        constable_id="PC-1", name="Test PC", badge="NM-1", lat=19.0225, lon=73.0187, junction_id="JNC-01"
    )
    engine = ChokePointEscalationEngine([constable], stall_speed_kmh=10.0, zone_radius_m=350.0, pin_radius_m=50.0)
    j1 = Junction(id="JNC-01", name="Seawoods", lat=19.0222, lon=73.0185, state=SignalState.FLUSH)
    junctions = {"JNC-01": j1}

    tel = AmbulanceTelemetry(
        ambulance_id="AMB-1",
        lat=19.0210,
        lon=73.0185,
        speed_kmh=5.0,
        heading=ApproachVector.NORTH,
        route_junction_ids=["JNC-01"],
    )
    alert1, is_new1, _ = engine.evaluate_telemetry(tel, junctions)
    assert alert1 is not None
    assert is_new1 is True
    assert alert1.location_pin_radius_m == 50.0
    assert alert1.real_officer_notified is False

    # Repeat slow telemetry -> no duplicate alert created
    alert2, is_new2, _ = engine.evaluate_telemetry(tel, junctions)
    assert alert2 is not None
    assert is_new2 is False
    assert alert2.alert_id == alert1.alert_id
    assert len(engine.escalation_history) == 1

    # Resume speed -> resolves active alert and preserves history
    fast_tel = tel.model_copy(update={"speed_kmh": 35.0})
    alert3, is_new3, resolved = engine.evaluate_telemetry(fast_tel, junctions)
    assert alert3 is None
    assert is_new3 is False
    assert resolved is not None
    assert resolved.status == EscalationStatus.RESOLVED
    assert len(engine.escalation_history) == 1

    # Empty constable list handled safely
    empty_engine = ChokePointEscalationEngine([])
    a, n, r = empty_engine.evaluate_telemetry(tel, junctions)
    assert (a, n, r) == (None, False, None)


def test_mqtt_payload_compatibility_and_wokwi_diagram():
    j1 = main.create_seed_junctions()["JNC-01"]
    j1.state = SignalState.FLUSH
    j1.active_green_vector = ApproachVector.NORTH
    j1.flush_duration_sec = 32

    payload = build_command_payload(j1, is_simulation=True)
    for key in ("junction_id", "mode", "green_vector", "flush_duration_sec", "perpendicular_bonus_sec"):
        assert key in payload
    assert payload["mode"] == "FLUSH"
    assert payload["green_vector"] == "NORTH"
    assert len(json.dumps(payload)) < 512  # Fits ESP32 StaticJsonDocument<512>

    bridge = SignalMQTTBridge(enabled=False)
    assert bridge.command_topic_for("JNC-01") == "greenwave/navimumbai/v1/junction/JNC-01/command"
    assert bridge.acoustic_sub_topic == "greenwave/navimumbai/v1/junction/+/acoustic_event"

    # Verify Wokwi diagram.json is valid JSON
    diagram_path = BACKEND_DIR.parent / "wokwi" / "diagram.json"
    diagram = json.loads(diagram_path.read_text(encoding="utf-8"))
    assert diagram["version"] == 1
    assert any(p["id"] == "esp" for p in diagram["parts"])
    assert any(p["id"] == "btn_siren" for p in diagram["parts"])

    # Verify Wokwi acoustic payload matches Pydantic schema
    esp_acoustic = {
        "node_id": "AC-01",
        "junction_id": "JNC-01",
        "approach_vector": "NORTH",
        "doppler_approaching": True,
        "confidence": 0.94,
        "queue_density_vehicles": 45,
        "source": "EDGE_ACOUSTIC_MQTT",
    }
    parsed = AcousticTriggerPayload.model_validate(esp_acoustic)
    assert parsed.junction_id == "JNC-01"


# --- 2. REST API & Validation Tests ---

def test_health_and_state_endpoints(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.json()["simulation_mode"] is True

    state = client.get("/api/v1/state").json()
    assert len(state["junctions"]) == 3
    assert state["metrics"]["total_junctions"] == 3


def test_acoustic_trigger_and_filters(client):
    # Unknown junction -> 404
    r404 = client.post(
        "/api/v1/triggers/acoustic",
        json={
            "node_id": "AC-01",
            "junction_id": "JNC-99",
            "approach_vector": "NORTH",
            "doppler_approaching": True,
            "confidence": 0.95,
        },
    )
    assert r404.status_code == 404

    # Low confidence -> IGNORED
    r_low = client.post(
        "/api/v1/triggers/acoustic",
        json={
            "node_id": "AC-01",
            "junction_id": "JNC-01",
            "approach_vector": "NORTH",
            "doppler_approaching": True,
            "confidence": 0.50,
        },
    )
    assert r_low.status_code == 200
    assert r_low.json()["status"] == "IGNORED"

    # Receding siren -> IGNORED
    r_rec = client.post(
        "/api/v1/triggers/acoustic",
        json={
            "node_id": "AC-01",
            "junction_id": "JNC-01",
            "approach_vector": "NORTH",
            "doppler_approaching": False,
            "confidence": 0.95,
        },
    )
    assert r_rec.status_code == 200
    assert r_rec.json()["status"] == "IGNORED"

    # Valid approaching high-confidence -> PREEMPTED
    r_ok = client.post(
        "/api/v1/triggers/acoustic",
        json={
            "node_id": "AC-01",
            "junction_id": "JNC-01",
            "approach_vector": "NORTH",
            "doppler_approaching": True,
            "confidence": 0.94,
            "queue_density_vehicles": 45,
        },
    )
    assert r_ok.status_code == 200
    body = r_ok.json()
    assert body["status"] == "PREEMPTED"
    assert 15 <= body["flush_seconds"] <= 90

    # Conflicting perpendicular vector deferred while NORTH green is held
    r_conflict = client.post(
        "/api/v1/triggers/acoustic",
        json={
            "node_id": "AC-02",
            "junction_id": "JNC-01",
            "approach_vector": "EAST",
            "doppler_approaching": True,
            "confidence": 0.96,
            "queue_density_vehicles": 30,
        },
    )
    assert r_conflict.status_code == 200
    assert r_conflict.json()["status"] == "CONFLICT_DEFERRED"


def test_full_gps_flow_preempt_stall_ack_clear_recovery(client):
    # 1. Approach JNC-01 (~380m south) with siren active -> FLUSH
    r1 = client.post(
        "/api/v1/telemetry/ambulance",
        json={
            "ambulance_id": "AMB-TEST-1",
            "lat": 19.0188,
            "lon": 73.0185,
            "speed_kmh": 45,
            "heading": "NORTH",
            "route_junction_ids": ["JNC-01", "JNC-02"],
            "siren_active": True,
            "queue_density_vehicles": 42,
        },
    )
    assert r1.status_code == 200
    assert r1.json()["actions"][0]["action"] == "PREEMPTED"

    # 2. Stall (<10 km/h) within 350m -> Escalation
    r2 = client.post(
        "/api/v1/telemetry/ambulance",
        json={
            "ambulance_id": "AMB-TEST-1",
            "lat": 19.0209,
            "lon": 73.0185,
            "speed_kmh": 4.0,
            "heading": "NORTH",
            "route_junction_ids": ["JNC-01", "JNC-02"],
            "siren_active": True,
        },
    )
    esc = r2.json()["active_escalation"]
    assert esc is not None
    assert r2.json()["escalation_is_new"] is True
    assert esc["real_officer_notified"] is False

    # Acknowledge escalation
    r_ack = client.post(f"/api/v1/escalations/{esc['alert_id']}/acknowledge")
    assert r_ack.status_code == 200
    assert r_ack.json()["status"] == "ACKNOWLEDGED"

    # 3. Clear JNC-01 (<=25m) -> RECOVERY + resolves escalation
    r3 = client.post(
        "/api/v1/telemetry/ambulance",
        json={
            "ambulance_id": "AMB-TEST-1",
            "lat": 19.0222,
            "lon": 73.0185,
            "speed_kmh": 40,
            "heading": "NORTH",
            "route_junction_ids": ["JNC-01", "JNC-02"],
            "siren_active": True,
        },
    )
    assert r3.status_code == 200
    assert any(a["action"] == "RECOVERY_STARTED" for a in r3.json()["actions"])

    state = client.get("/api/v1/state").json()
    j1 = next(j for j in state["junctions"] if j["id"] == "JNC-01")
    j2 = next(j for j in state["junctions"] if j["id"] == "JNC-02")
    assert j1["state"] == "RECOVERY"
    assert j1["perpendicular_bonus_sec"] == 12
    assert j2["state"] == "NORMAL"
    assert state["metrics"]["active_escalations"] == 0


def test_api_input_validation_errors(client):
    # Invalid latitude > 90
    bad_lat = client.post(
        "/api/v1/telemetry/ambulance",
        json={
            "ambulance_id": "AMB-BAD",
            "lat": 120.0,
            "lon": 73.0,
            "speed_kmh": 40,
            "heading": "NORTH",
            "route_junction_ids": ["JNC-01"],
        },
    )
    assert bad_lat.status_code == 422

    # Invalid negative speed
    bad_speed = client.post(
        "/api/v1/telemetry/ambulance",
        json={
            "ambulance_id": "AMB-BAD",
            "lat": 19.02,
            "lon": 73.01,
            "speed_kmh": -10,
            "heading": "NORTH",
            "route_junction_ids": ["JNC-01"],
        },
    )
    assert bad_speed.status_code == 422

    # Invalid confidence > 1.0
    bad_conf = client.post(
        "/api/v1/triggers/acoustic",
        json={
            "node_id": "AC-01",
            "junction_id": "JNC-01",
            "approach_vector": "NORTH",
            "doppler_approaching": True,
            "confidence": 1.5,
        },
    )
    assert bad_conf.status_code == 422


def test_manual_override_query_and_body(client):
    # Legacy query parameter format
    r1 = client.post("/api/v1/iccc/override/JNC-02?state=FLUSH&vector=EAST")
    assert r1.status_code == 200
    assert r1.json()["state"] == "FLUSH"
    assert r1.json()["active_green_vector"] == "EAST"

    # JSON body format
    r2 = client.post(
        "/api/v1/iccc/override/JNC-02",
        json={"state": "NORMAL", "vector": "EAST", "operator_id": "OP-1", "reason": "Test restore"},
    )
    assert r2.status_code == 200
    assert r2.json()["state"] == "NORMAL"


def test_websocket_initial_state_and_live_broadcast(client):
    with client.websocket_connect("/ws/dashboard") as ws:
        initial = ws.receive_json()
        assert initial["event"] == "INITIAL_STATE"
        assert len(initial["data"]["junctions"]) == 3

        # Ping/Pong health check
        ws.send_text("ping")
        pong = ws.receive_json()
        assert pong["event"] == "PONG"

        # Trigger override and verify live SIGNAL_STATE_CHANGED push
        r = client.post("/api/v1/iccc/override/JNC-03?state=FLUSH&vector=NORTH")
        assert r.status_code == 200

        seen_events = set()
        for _ in range(4):
            msg = ws.receive_json()
            seen_events.add(msg["event"])
            if "SIGNAL_STATE_CHANGED" in seen_events:
                break
        assert "SIGNAL_STATE_CHANGED" in seen_events


def test_mqtt_inbound_acoustic_message_handler():
    """Verify ESP32 acoustic JSON published to MQTT parses and triggers callback."""
    received = []

    class FakeMsg:
        topic = "greenwave/navimumbai/v1/junction/JNC-01/acoustic_event"
        payload = json.dumps(
            {
                "node_id": "AC-01",
                "junction_id": "JNC-01",
                "approach_vector": "NORTH",
                "doppler_approaching": True,
                "confidence": 0.94,
                "queue_density_vehicles": 45,
            }
        ).encode("utf-8")

    bridge = SignalMQTTBridge(enabled=False)
    bridge._schedule_coro = lambda coro: received.append(coro)
    bridge.on_acoustic_event = lambda payload: payload

    bridge._handle_message(None, None, FakeMsg())
    assert bridge.rx_count == 1
    assert bridge.rx_errors == 0
    assert len(received) == 1
    assert received[0].junction_id == "JNC-01"
    assert received[0].confidence == pytest.approx(0.94)

    # Malformed JSON is counted in rx_errors and rejected safely
    class BadMsg:
        topic = "greenwave/navimumbai/v1/junction/JNC-01/acoustic_event"
        payload = b"{not-valid-json"

    bridge._handle_message(None, None, BadMsg())
    assert bridge.rx_errors == 1

