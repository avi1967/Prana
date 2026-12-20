# PRANA — Adaptive Zero-Install Ambulance Emergency Corridor System

**Hackathon:** IIT Madras Road Safety Innovation Challenge 2027 (CoERS / RBG Labs)  
**Theme:** Theme 3 — *Emergency Care that Saves Crash Victims*  
**Repository:** [MahikaNanda2006/RoadSafetyHackathon](https://github.com/MahikaNanda2006/RoadSafetyHackathon)  
**Status:** Competition-ready Proof of Concept (Simulation Mode by default)

> **IMPORTANT SAFETY & PROTOTYPE NOTICE**  
> This application is a **hackathon simulation prototype**. It runs in `SIMULATION_MODE=true` by default and must **NEVER** be connected directly to live public traffic signal controllers without authorized municipal integration, formal safety validation, and fail-safe hardware interlocks.  
> - External partner feeds (Google Maps, Mappls, Swiggy, Zomato, Uber, Ola) use clearly labeled **`SIMULATED_ADAPTER`** mock interfaces when credentials are absent.  
> - Beat constable escalations use **`MOCK_POLICE_DISPATCH_ADAPTER`** — **no real police officer is contacted**.  
> - The default public HiveMQ broker (`broker.hivemq.com:1883`) is strictly for **non-sensitive demonstration payloads** — never transmit PII or secrets over it.

---

## 1. Problem Statement & Target Users

Emergency ambulances in dense Indian urban corridors lose critical golden-hour minutes waiting behind queued vehicles at signalized intersections and stalling inside congested choke points even when signals turn green.

**Target Road Users & Stakeholders:**
- **Crash victims & patients** inside emergency ambulances requiring uninterrupted golden-hour transport.
- **Ambulance crews** navigating dense urban intersections without costly dedicated onboard RF/V2X hardware.
- **Two-wheelers, commuters & gig-delivery riders** who need advance spatial audio/visual warnings to clear lanes safely.
- **Traffic police / ICCC operators** who need real-time visibility and targeted intervention pins when a green wave stalls.
- **Cross-street commuters** whose queued traffic must be fairly compensated after emergency preemption ends.

---

## 2. Proposed Solution: Five Interconnected Modules

| Module | Name | Implemented Logic |
| --- | --- | --- |
| **Module 1** | **Dual-Source Emergency Detection** | **1A. GPS Telemetry** (`POST /api/v1/telemetry/ambulance`): ambulance ID, validated WGS-84 coordinates, speed, heading, siren status, deduplicated junction route. **1B. Acoustic Edge Detection** (`POST /api/v1/triggers/acoustic` **and** MQTT subscriber on `greenwave/navimumbai/v1/junction/+/acoustic_event`): enforces Doppler approaching check and confidence threshold (`>= 0.75`). Both feed the exact same preemption pipeline. |
| **Module 2** | **Dynamic Queue-Flush Engine** | Computes required green drain time using $t_{\text{flush}} = \text{clamp}_{[15, 90]}\left(\left\lceil \frac{Q}{\max(L \cdot s, 0.2)} + t_{\text{lost}} \right\rceil\right)$ with full breakdown metadata and explicit data source labeling (`SIMULATED`, `ACOUSTIC_EDGE`, `MANUAL_INPUT`, `TRAFFIC_API`). |
| **Module 3** | **Zero-Install Alert Hub** | Pluggable adapter architecture (`AlertChannelAdapter`) producing structured, deduplicated, timestamped alert records for Navigation APIs (Google Maps / Mappls), Gig-Fleet SDKs (Swiggy / Zomato / Uber / Ola), and Roadside VMS LED boards. Clearly marked `SIMULATED_ADAPTER` without live partner keys. |
| **Module 4** | **Choke-Point Escalation** | Triggers when ambulance speed drops below **10 km/h** inside an active **350 m FLUSH zone**. Selects the nearest on-duty beat constable, computes great-circle distance, attaches a **50 m location pin radius**, deduplicates repeated slow telemetry, preserves escalation history, and supports operator **Acknowledge / Resolve** workflows. |
| **Module 5** | **Corridor Recovery Engine** | When an ambulance clears a junction within **25 m** (or after the flush safety timeout expires), transitions the junction independently to **RECOVERY** for **300 seconds**, granting **+12 s perpendicular bonus green** per cycle, pushing commands over MQTT, showing live countdowns, and automatically restoring **NORMAL** when recovery expires. |

### Novelty & Differentiation
- **Zero-install approach** — works with standard smartphone GPS telemetry + low-cost acoustic edge nodes instead of proprietary city-wide OBU/RSU hardware.
- **Physics-based queue flushing** instead of static distance triggers, reducing unnecessary gridlock while ensuring queued vehicles clear before the ambulance arrives.
- **Closed-loop stall recovery** detects when preemption alone fails (`< 10 km/h`) and routes actionable 50 m escalation pins to beat constables.
- **Fairness-aware recovery** compensates perpendicular cross-traffic for 5 minutes after emergency passage.

---

## 3. System Architecture

```mermaid
flowchart LR
    subgraph Edge["Edge & Field Inputs (Demo)"]
        W["ESP32 / Wokwi Node\n(SIREN_TRIG Button + 6 LEDs + VMS)"]
        G["Ambulance GPS Telemetry\n(Dashboard / demo_runner.py)"]
    end

    subgraph Broker["MQTT Broker (Public Demo)"]
        M["broker.hivemq.com:1883\ngreenwave/navimumbai/v1"]
    end

    subgraph Backend["FastAPI Backend (:8001)"]
        API["REST + WebSocket API\n(main.py)"]
        M1["Module 1: Dual Detection\n& Conflict Guard"]
        M2["Module 2: QueueFlushEngine\n(15s - 90s)"]
        M3["Module 3: ZeroInstallAlertHub\n(Mock Adapters)"]
        M4["Module 4: ChokePoint\nEscalation Engine"]
        M5["Module 5: CorridorRecovery\nEngine (300s / +12s)"]
        MB["Bidirectional MQTT Bridge\n(mqtt_bridge.py)"]
    end

    subgraph UI["Control Room Dashboard (:5173)"]
        FE["React + TypeScript + Vite\nTailwind CSS + Leaflet Map"]
    end

    W -- "PUB acoustic_event & status" --> M
    M -- "SUB acoustic_event & status" --> MB
    MB -- "PUB command (FLUSH/RECOVERY/NORMAL)" --> M
    M -- "SUB command" --> W
    G -- "POST /api/v1/telemetry/ambulance" --> API
    MB --> M1
    API --> M1
    M1 --> M2 --> M3
    API --> M4
    API --> M5
    M5 --> MB
    API <-->|"WS /ws/dashboard + REST"| FE
```

---

## 4. Technology Stack

- **Backend:** Python 3.13, FastAPI, Uvicorn, Pydantic v2, pydantic-settings, paho-mqtt 2.1, httpx
- **Frontend:** React 18, TypeScript, Vite 5, Tailwind CSS 3, Leaflet / OpenStreetMap (free standard tiles), Lucide React
- **IoT / Hardware Simulation:** ESP32 DevKit C v4 (Wokwi), ArduinoJson, PubSubClient, HiveMQ public MQTT broker
- **Testing:** pytest, FastAPI TestClient, WebSocket test client, TypeScript compiler (`tsc`), Vite production build

---

## 5. Project Structure

```text
RoadSafetyHackathon/
├── .env.example                       # Complete backend environment variable template
├── .gitignore
├── README.md                          # Project & hackathon documentation
├── start-green-wave.bat               # One-click Windows launcher (backend + frontend)
├── Wokwi-code                         # Original combined sketch & diagram (preserved)
├── wokwi/                             # Clean, ready-to-import Wokwi ESP32 project
│   ├── sketch.ino                     # Non-blocking fail-safe ESP32 firmware
│   ├── diagram.json                   # Validated ESP32 LED + pushbutton wiring JSON
│   ├── libraries.txt                  # PubSubClient, ArduinoJson
│   └── wokwi.toml                     # Wokwi descriptor
├── green-wave-backend/
│   ├── config.py                      # Environment-driven Pydantic Settings
│   ├── models.py                      # Validated schemas & enums
│   ├── engines.py                     # Modules 2, 3, 4, 5 & haversine utilities
│   ├── mqtt_bridge.py                 # Bidirectional MQTT bridge (pub + sub + reconnect)
│   ├── console_monitor.py             # Windows-safe ANSI terminal logger
│   ├── main.py                        # FastAPI server (port 8001) + WebSocket hub
│   ├── demo_runner.py                 # Repeatable 5-module CLI demo runner
│   ├── requirements.txt               # Python dependencies
│   └── tests/
│       └── test_green_wave.py         # Automated pytest suite (13 tests)
└── frontend/
    ├── .env.example
    ├── package.json
    ├── vite.config.ts                 # Proxies /api and /ws -> 127.0.0.1:8001
    ├── tsconfig.json
    ├── tailwind.config.js
    └── src/
        ├── App.tsx                    # Top bar, KPIs, WS reconnect, layout, footer
        ├── api.ts                     # REST & WebSocket API client
        ├── types.ts                   # Shared TypeScript interfaces
        ├── index.css                  # Dark theme & Leaflet styles
        └── components/
            ├── CorridorMap.tsx        # Live Leaflet corridor map & 50m stall pins
            ├── JunctionPanel.tsx      # Signal cards, countdowns, manual overrides
            ├── AmbulanceMonitor.tsx   # Live telemetry, ETA, stall badge
            ├── SimulationPanel.tsx    # Live API demo controls + 1-click guided demo
            └── AlertAndEventPanel.tsx # Events, Escalations (Ack/Resolve), Hub, Flush calc
```

---

## 6. Installation Instructions (Windows 11 / PowerShell)

### Prerequisites
- Python **3.11+** (tested on **Python 3.13.3**)
- Node.js **20+** (tested on **Node.js v22.15.0**)
- Internet access only if connecting to `broker.hivemq.com:1883` and loading map tiles

> **PowerShell note:** On Windows machines where `npm.ps1` is blocked by execution policy, use **`npm.cmd`** instead of `npm`.

### Backend Setup
```powershell
cd green-wave-backend
python -m pip install -r requirements.txt
```

*(Optional)* Copy the environment template if you want to customize ports, timers, or broker settings:
```powershell
copy ..\.env.example .env
```

### Frontend Setup
```powershell
cd frontend
npm.cmd install
```

---

## 7. Running the Project

### Option A — Quick Launcher (Windows)
Double-click `start-green-wave.bat` (opens Backend on `:8001` and Frontend on `:5173` in separate terminal windows).

### Option B — Manual Start (Recommended for Demo)

**Terminal 1 — FastAPI Backend (port 8001):**
```powershell
cd green-wave-backend
python main.py
```
*(Or with live reload: `python -m uvicorn main:app --host 0.0.0.0 --port 8001 --reload`)*  
Open interactive API docs at `http://127.0.0.1:8001/docs`.

**Terminal 2 — Control Room Dashboard (port 5173):**
```powershell
cd frontend
npm.cmd run dev
```
Open **`http://localhost:5173`**. Vite automatically proxies `/api` and `/ws` to `http://127.0.0.1:8001`.

**Terminal 3 — Optional CLI Demo Runner:**
```powershell
cd green-wave-backend
python demo_runner.py
```
Flags:
- `--fast` — short 0.25s pauses for rapid verification
- `--include-acoustic` — also demonstrates Doppler receding & low-confidence filtering
- `--wait-normal` — waits the full `RECOVERY_DURATION_SEC` (300s default) instead of restoring `NORMAL` manually

---

## 8. MQTT & Wokwi ESP32 Hardware Setup

### Matching MQTT Contract
| Direction | Topic | Payload Keys |
| --- | --- | --- |
| Backend → ESP32 | `greenwave/navimumbai/v1/junction/JNC-01/command` | `junction_id`, `mode` (`NORMAL`/`FLUSH`/`RECOVERY`), `green_vector`, `flush_duration_sec`, `perpendicular_bonus_sec`, `event_id`, `version`, `timestamp`, `is_simulation` |
| ESP32 → Backend | `greenwave/navimumbai/v1/junction/JNC-01/acoustic_event` | `node_id`, `junction_id`, `approach_vector`, `doppler_approaching`, `confidence`, `queue_density_vehicles`, `source` |
| ESP32 → Backend | `greenwave/navimumbai/v1/junction/JNC-01/status` | `junction_id`, `node_id`, `mode`, `green_vector`, `perpendicular_bonus_sec`, `uptime_sec`, `ack_event_id` |

### Running in Wokwi
1. Create a new **ESP32** project at [wokwi.com](https://wokwi.com/).
2. Copy the contents of:
   - `wokwi/sketch.ino` → `sketch.ino`
   - `wokwi/diagram.json` → `diagram.json`
   - `wokwi/libraries.txt` → `libraries.txt` (adds `PubSubClient` and `ArduinoJson`)
3. Start the simulation while your backend runs with `MQTT_ENABLED=true`.
4. Verify in the Wokwi Serial Monitor that it prints `CONNECTED!` and `Subscribed to: greenwave/navimumbai/v1/junction/JNC-01/command`.
5. Press the green **`SIREN_TRIG`** button (GPIO 4):
   - ESP32 publishes an acoustic Doppler event over MQTT.
   - Python receives it, runs `QueueFlushEngine` (Module 2), broadcasts Zero-Install alerts (Module 3), updates the dashboard live via WebSocket, and publishes `FLUSH` back to the ESP32.
   - ESP32 holds NS green LED on and strobes the blue **`VMS_ALERT`** LED.

*(Hardware note: GPIO 12 is a strapping pin on physical ESP32 dev boards — safe in Wokwi simulation, remap to e.g. GPIO 32 before physical PCB deployment.)*

---

## 9. Key REST & WebSocket Endpoints

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/health` | Backend health, simulation flag, MQTT & WS client status |
| `GET` | `/api/v1/state` | Full dashboard state snapshot + live metrics |
| `POST` | `/api/v1/triggers/acoustic` | Module 1B acoustic siren webhook (threshold `0.75`, Doppler check) |
| `POST` | `/api/v1/telemetry/ambulance` | Module 1A GPS ingestion + Module 2/3 preemption + Module 4 stall + Module 5 clearance |
| `POST` | `/api/v1/iccc/override/{junction_id}` | Manual operator override (supports both query params and JSON body) |
| `POST` | `/api/v1/queue/calculate` | Module 2 interactive queue-flush calculator |
| `GET` | `/api/v1/escalations` | Active escalations and historical audit log |
| `POST` | `/api/v1/escalations/{alert_id}/acknowledge` | Acknowledge an active choke-point escalation |
| `POST` | `/api/v1/escalations/{alert_id}/resolve` | Resolve an escalation |
| `GET` | `/api/v1/alerts` | Recent Zero-Install Alert Hub records |
| `GET` | `/api/v1/events` | Chronological corridor event timeline |
| `GET` | `/api/v1/mqtt/status` | MQTT broker connection, counters & last payloads |
| `POST` | `/api/v1/mqtt/reconnect` | Trigger MQTT reconnection attempt |
| `POST` | `/api/v1/demo/reset` | Reset corridor to clean `NORMAL` state for repeatable demos |
| `WS` | `/ws/dashboard` | Real-time state stream (`INITIAL_STATE`, `SIGNAL_STATE_CHANGED`, `AMBULANCE_POSITION`, `CONSTABLE_ESCALATION`, `ESCALATION_UPDATED`, `ZERO_INSTALL_ALERT`, `CORRIDOR_EVENT`, `MQTT_STATUS`) |

---

## 10. Two-Minute Live Demo Script (For Judges)

1. Open the dashboard at `http://localhost:5173`. Show all 3 Navi Mumbai junctions in **`NORMAL`** state with `SIMULATION MODE` and `MQTT` status pills visible.
2. Click **`Run Guided 5-Module Demo`** (or run `python green-wave-backend/demo_runner.py` in a terminal):
   - **Detection & Flush:** Ambulance spawns 380 m south of `JNC-01`; `QueueFlushEngine` computes dynamic green flush duration (`28s` for 42 vehicles across 3 lanes @ 0.60 vps/lane + 4s lost time). `JNC-01` turns emerald **`FLUSH`**, and Zero-Install Hub logs simulated Navigation / Fleet / VMS payloads.
   - **Choke-Point Escalation:** Ambulance speed drops to `4 km/h` inside the 350 m zone → red **50 m pin ring** appears on the map, nearest simulated beat constable is linked, and the alert appears under **Stalls** with `real_officer_notified: false`.
   - **Clearance & Recovery:** Ambulance clears `JNC-01` (`≤ 25 m`) → junction transitions to amber **`RECOVERY`** with a **300s countdown** and **`+12s`** perpendicular bonus green; the stall escalation resolves automatically.
3. Click **`Test Filter (0.50)`** to show low-confidence acoustic noise is safely filtered out, then open the **`Flush`** calculator tab to demonstrate dynamic clamping (`15s`–`90s`).
4. *(If Wokwi is open)* Press **`SIREN_TRIG`** on the ESP32 to show live bidirectional MQTT triggering `FLUSH` on both the dashboard and LEDs.

---

## 11. Environment Variables

See [`.env.example`](.env.example) for all configuration options. No API keys are required to run the full prototype. Optional keys (`GOOGLE_MAPS_API_KEY`, `MAPPLS_API_KEY`, `SWIGGY_FLEET_WEBHOOK_URL`, `ZOMATO_FLEET_WEBHOOK_URL`, `POLICE_DISPATCH_WEBHOOK_URL`) are strictly placeholder integration hooks and stay in simulated dry-run mode until real authorized partner endpoints are implemented.

---

## 12. Testing & Actual Verification Results

### Run Automated Tests
```powershell
python -m pytest green-wave-backend/tests/test_green_wave.py -v
```

### Build Frontend
```powershell
cd frontend
npm.cmd run build
```

### Known Test Coverage
- Haversine distance calculation accuracy
- Queue-flush calculation, effective flow, and `15s`–`90s` clamping
- Zero-Install Alert Hub deduplication and adapter metadata
- Independent multi-junction recovery initiation and expiration
- Flush safety timeout fail-safe transition to `RECOVERY`
- Choke-point escalation detection, deduplication, resolution, and empty-constable guard
- MQTT command payload compatibility (fits ESP32 `StaticJsonDocument<512>`), topic names, and valid `wokwi/diagram.json`
- REST validation errors (`422` for invalid lat/lon, negative speed, out-of-range confidence; `404` for unknown junction)
- Acoustic filtering (low confidence & receding Doppler ignored) + conflict guard for competing green vectors
- Full GPS workflow (`FLUSH` → stall → acknowledge → clear → `RECOVERY`)
- Manual override via both query parameters and JSON body
- WebSocket `INITIAL_STATE` sync, `ping`/`PONG`, and live `SIGNAL_STATE_CHANGED` broadcast

---

## 13. Known Limitations & Production Readiness Gaps

- **In-memory state:** Junctions, ambulances, events, and escalation logs reset when the backend restarts (suitable for PoC; production requires Redis/PostgreSQL).
- **Simulated traffic queues & adapters:** Queue density defaults to junction estimates unless supplied via acoustic/manual input. Live traffic APIs (Mappls/Google Maps) and gig-fleet SDKs require commercial partner contracts and credentials.
- **No live police or signal controller integration:** Production deployment requires municipal traffic authority approval, certified signal-controller hardware interlocks (e.g., NTCIP / Indian ATCS protocols), encrypted mutual-TLS MQTT broker (replacing public HiveMQ), and operator RBAC/authentication.
- **Audio ML model not bundled:** Acoustic edge detection currently consumes structured Doppler/confidence JSON from the ESP32/RPi webhook or MQTT node. Training and benchmarking an on-device Indian-traffic siren classifier (handling honking, rain, night noise, and Doppler shift) is the next R&D phase.
- **Map tiles require internet:** Leaflet uses free OpenStreetMap standard tiles (`tile.openstreetmap.org`) over HTTPS; if tiles fail to load, the map falls back to a coordinate grid overlay keeping all GPS markers, routes, and zones interactive.
- **Measured real-world impact not claimed:** No fabricated crash-reduction or travel-time-savings statistics are reported. Field pilot trials with hospital/police partners are required before making quantitative safety claims.

---

## 14. Deployment Notes

- **Backend:** Deploy `green-wave-backend/` behind HTTPS/WSS using Gunicorn/Uvicorn workers (note: use a single worker while state is in-memory, or move state to Redis before scaling horizontally). Set `CORS_ORIGINS` to the deployed frontend origin and disable public HiveMQ in favor of a private TLS broker with authentication.
- **Frontend:** Build static assets with `npm.cmd run build` (outputs to `frontend/dist/`) and serve via Nginx/Vercel/Netlify with `VITE_API_BASE_URL` and `VITE_WS_URL` pointing to the backend.

---

## 15. Team & Contributions

- **System Architecture & Backend (FastAPI / Engines / MQTT):** Mahika Nanda
- **IoT / ESP32 Wokwi Hardware & Acoustic Edge Integration:** Avisha Moghe
- **Frontend Control Room Dashboard (React / TypeScript / Leaflet):** Avisha Moghe
- **Testing, Safety Audit & Hackathon Demo:** Manasvi Pardeshi

---

## 16. Submission Materials

- **Google Drive Folder (Source Code, Demo Video, Idea Document & PPT):** [Open Submission Folder](https://drive.google.com/drive/folders/1Eb2XZrPmq-DskbNZhEUL6XkTB5t2WENT?usp=drive_link)
