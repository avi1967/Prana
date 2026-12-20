"""Repeatable 5-module demonstration runner for the Green Wave backend.

Runs the complete hackathon workflow against the live FastAPI server (default
http://127.0.0.1:8001) so judges can observe terminal logs, dashboard updates,
and ESP32/Wokwi LED state changes in real time.

Usage:
    python demo_runner.py
    python demo_runner.py --fast
    python demo_runner.py --include-acoustic
    python demo_runner.py --base-url http://127.0.0.1:8001
"""
import argparse
import sys
import time
from typing import Any, Dict

import httpx

DEFAULT_BASE_URL = "http://127.0.0.1:8001"
ROUTE = ["JNC-01", "JNC-02", "JNC-03"]
AMBULANCE_ID = "AMB-MH43-108"
JNC_01 = (19.0222, 73.0185)


def banner(step: int, title: str):
    line = "=" * 72
    print(f"\n{line}")
    print(f"  STEP {step:02d} | {title}")
    print(f"{line}")


def pause(seconds: float, fast: bool):
    time.sleep(0.25 if fast else seconds)


def post_json(client: httpx.Client, path: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    resp = client.post(path, json=payload, timeout=10.0)
    resp.raise_for_status()
    return resp.json()


def get_json(client: httpx.Client, path: str) -> Dict[str, Any]:
    resp = client.get(path, timeout=10.0)
    resp.raise_for_status()
    return resp.json()


def print_junction_states(state: Dict[str, Any]):
    print("  Junction States:")
    for j in state["junctions"]:
        extra = ""
        if j["state"] == "FLUSH":
            extra = f" | green={j['active_green_vector']} | flush={j['flush_duration_sec']}s"
        elif j["state"] == "RECOVERY":
            extra = f" | cross_bonus=+{j['perpendicular_bonus_sec']}s"
        print(f"    - {j['id']} ({j['name']}): {j['state']}{extra}")


def run_demo(base_url: str, fast: bool, include_acoustic: bool, wait_normal: bool):
    print("\nGREEN WAVE — IIT Madras RSIC 2027 End-to-End Demo Runner")
    print(f"Target API : {base_url}")
    print(f"Mode       : {'FAST' if fast else 'PACED (for live demo)'}")
    print("Safety     : Simulated demo corridor only. No real traffic signals or police contacted.\n")

    with httpx.Client(base_url=base_url) as client:
        # Step 1: Health check & reset to NORMAL
        banner(1, "Reset corridor to NORMAL baseline operation")
        health = get_json(client, "/api/v1/health")
        print(f"  Backend OK | version={health['version']} | mqtt_connected={health['mqtt_connected']}")
        reset_res = post_json(client, "/api/v1/demo/reset", {})
        print_junction_states(reset_res["state"])
        pause(2.0, fast)

        # Step 2: Calculate queue flush time explicitly (Module 2 preview)
        banner(2, "Preview Dynamic Queue-Flush Calculation (Module 2)")
        calc = post_json(
            client,
            "/api/v1/queue/calculate",
            {
                "queue_vehicles": 42,
                "lanes": 3,
                "saturation_flow_vps": 0.60,
                "startup_lost_time_sec": 4.0,
                "data_source": "SIMULATED",
            },
        )
        print(
            f"  Queue={calc['queue_vehicles']} veh | Effective Flow={calc['effective_flow_vps']} vps | "
            f"Raw={calc['raw_drain_time_sec']}s -> Flush={calc['flush_duration_sec']}s (clamped={calc['was_clamped']})"
        )
        pause(2.0, fast)

        # Step 3: Optionally verify acoustic filter (low confidence rejected, high triggers)
        if include_acoustic:
            banner(3, "Acoustic Edge Filter & Doppler Verification (Module 1B)")
            low = post_json(
                client,
                "/api/v1/triggers/acoustic",
                {
                    "node_id": "AC-01",
                    "junction_id": "JNC-01",
                    "approach_vector": "NORTH",
                    "doppler_approaching": True,
                    "confidence": 0.50,
                    "queue_density_vehicles": 40,
                },
            )
            print(f"  Low-confidence (0.50) -> {low['status']} ({low.get('reason')})")
            receding = post_json(
                client,
                "/api/v1/triggers/acoustic",
                {
                    "node_id": "AC-01",
                    "junction_id": "JNC-01",
                    "approach_vector": "NORTH",
                    "doppler_approaching": False,
                    "confidence": 0.95,
                    "queue_density_vehicles": 40,
                },
            )
            print(f"  Receding siren        -> {receding['status']} ({receding.get('reason')})")
            pause(1.5, fast)
        else:
            banner(3, "Verify low-confidence acoustic trigger is safely ignored")
            low = post_json(
                client,
                "/api/v1/triggers/acoustic",
                {
                    "node_id": "AC-01",
                    "junction_id": "JNC-01",
                    "approach_vector": "NORTH",
                    "doppler_approaching": True,
                    "confidence": 0.52,
                    "queue_density_vehicles": 42,
                },
            )
            print(f"  Result: {low['status']} | {low.get('reason')}")
            pause(1.5, fast)

        # Step 4: Ambulance approaching JNC-01 (380m south) -> GPS Detection + FLUSH + Zero-Install Alerts
        banner(4, "Ambulance approaches JNC-01 -> Preempt FLUSH & Alert Hub (Modules 1A/2/3)")
        approach_res = post_json(
            client,
            "/api/v1/telemetry/ambulance",
            {
                "ambulance_id": AMBULANCE_ID,
                "lat": 19.0188,
                "lon": JNC_01[1],
                "speed_kmh": 45.0,
                "heading": "NORTH",
                "route_junction_ids": ROUTE,
                "siren_active": True,
                "queue_density_vehicles": 42,
            },
        )
        print(f"  Actions: {approach_res['actions']}")
        state = get_json(client, "/api/v1/state")
        print_junction_states(state)
        alerts = state["recent_zero_install_alerts"]
        if alerts:
            latest = alerts[-1]
            print(
                f"  Zero-Install Alert {latest['alert_id']} | status={latest['status']} | "
                f"channels={list(latest['channels'].keys())} (ALL SIMULATED)"
            )
        pause(2.5, fast)

        # Step 5: Simulate ambulance stuck (< 10 km/h inside 350m active FLUSH zone)
        banner(5, "Simulate Choke-Point Stall (<10 km/h) -> Constable Escalation (Module 4)")
        stall_res = post_json(
            client,
            "/api/v1/telemetry/ambulance",
            {
                "ambulance_id": AMBULANCE_ID,
                "lat": 19.0209,
                "lon": JNC_01[1],
                "speed_kmh": 4.2,
                "heading": "NORTH",
                "route_junction_ids": ROUTE,
                "siren_active": True,
                "queue_density_vehicles": 42,
            },
        )
        esc = stall_res.get("active_escalation")
        if esc:
            print(
                f"  Escalation {esc['alert_id']} | new={stall_res['escalation_is_new']} | "
                f"constable={esc['constable']['name']} ({int(esc['distance_to_constable_m'])}m away)"
            )
            print(
                f"  Pin radius={esc['location_pin_radius_m']}m | "
                f"real_officer_notified={esc['real_officer_notified']} (MOCK ADAPTER)"
            )
        pause(3.0, fast)

        # Step 6: Duplicate stall packet check (must NOT emit duplicate escalation alert)
        banner(6, "Verify duplicate stall telemetry does not spam escalation alerts")
        dup_res = post_json(
            client,
            "/api/v1/telemetry/ambulance",
            {
                "ambulance_id": AMBULANCE_ID,
                "lat": 19.0210,
                "lon": JNC_01[1],
                "speed_kmh": 3.5,
                "heading": "NORTH",
                "route_junction_ids": ROUTE,
                "siren_active": True,
            },
        )
        print(f"  Duplicate packet -> escalation_is_new={dup_res['escalation_is_new']}")
        pause(1.5, fast)

        # Step 7: Ambulance clears JNC-01 (<= 25m) -> 300s RECOVERY
        banner(7, "Ambulance clears JNC-01 -> Start 300s RECOVERY (+12s bonus) (Module 5)")
        clear_res = post_json(
            client,
            "/api/v1/telemetry/ambulance",
            {
                "ambulance_id": AMBULANCE_ID,
                "lat": JNC_01[0],
                "lon": JNC_01[1],
                "speed_kmh": 42.0,
                "heading": "NORTH",
                "route_junction_ids": ROUTE,
                "siren_active": True,
            },
        )
        print(f"  Actions: {clear_res['actions']}")
        state = get_json(client, "/api/v1/state")
        print_junction_states(state)
        pause(2.5, fast)

        # Step 8: Restore NORMAL operation (manual operator restore unless waiting 300s)
        if wait_normal:
            rec_sec = int(state["config"]["recovery_duration_sec"])
            banner(8, f"Waiting {rec_sec + 2}s for automatic recovery expiration")
            time.sleep(rec_sec + 2)
        else:
            banner(8, "Restore JNC-01 to NORMAL (demonstrates operator restore; timer is 300s)")
            post_json(
                client,
                "/api/v1/iccc/override/JNC-01",
                {
                    "state": "NORMAL",
                    "vector": "NORTH",
                    "operator_id": "DEMO-RUNNER",
                    "reason": "Demo completion restore (automatic timer is 300s)",
                },
            )
        final_state = get_json(client, "/api/v1/state")
        print_junction_states(final_state)

        print("\nDEMO SUMMARY:")
        print(f"  Total Events Logged       : {final_state['metrics']['total_events']}")
        print(f"  Total Zero-Install Alerts : {final_state['metrics']['total_zero_install_alerts']}")
        print(f"  Total Escalations Recorded: {final_state['metrics']['total_escalations']}")
        print(f"  MQTT TX Commands Published: {final_state['mqtt']['tx_count']}")
        print("\nAll 5 modules demonstrated successfully!\n")


def main():
    parser = argparse.ArgumentParser(description="Green Wave 5-Module Demo Runner")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="FastAPI base URL")
    parser.add_argument("--fast", action="store_true", help="Short pauses between steps")
    parser.add_argument(
        "--include-acoustic",
        action="store_true",
        help="Run extra receding-siren acoustic filter check",
    )
    parser.add_argument(
        "--wait-normal",
        action="store_true",
        help="Wait full recovery duration instead of sending manual NORMAL restore",
    )
    args = parser.parse_args()

    try:
        run_demo(args.base_url, args.fast, args.include_acoustic, args.wait_normal)
    except httpx.ConnectError:
        print(
            f"\nERROR: Could not connect to {args.base_url}. "
            "Start the backend first:\n  cd green-wave-backend && python main.py\n",
            file=sys.stderr,
        )
        sys.exit(1)
    except httpx.HTTPStatusError as exc:
        print(f"\nERROR: API returned {exc.response.status_code}: {exc.response.text}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
