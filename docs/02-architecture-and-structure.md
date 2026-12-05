# 2. System Architecture & Repository Structure

## 2.1 System Architecture Diagram

```mermaid
flowchart TB
    subgraph Edge["A. Smart Wristband (Simulated First, ESP32 + PlatformIO Later)"]
        WB_Sensors["MPU6050 Motion + MAX30102 (Simulated/Null) + GPS"]
        WB_Alarm["Local Buzzer + Vibration + Cancel Button (Offline-Capable)"]
        WB_Queue["Persistent Event Queue & Retry Worker"]
        WB_Sensors --> WB_Alarm --> WB_Queue
    end

    subgraph Clients["Frontend Clients (React + Vite + TypeScript + Tailwind CSS on Vercel)"]
        PatientPWA["B. Patient & Family PWA\n(Profile, SOS, Tracking, History, Expenses)"]
        HospitalDash["C. Hospital Dashboard\n(Real-Time Triage, Accept/Decline, Treatment/Expenses)"]
        DriverPWA["D. Driver PWA\n(Dispatch, Live GPS, Status, OSRM Navigation)"]
    end

    subgraph Backend["E. Backend (Python FastAPI on Railway / Render)"]
        REST["REST API (/api/v1)\nAuth, RBAC, Device API Key Auth"]
        WS["In-Process WebSocket Manager\n(No Redis for Prototype)"]
        AlertEngine["Emergency Alert & Deduplication Engine"]
        DispatchEngine["Hospital & Ambulance Dispatch Engine\n(PostGIS Nearest Query)"]
        Watchdog["Asyncio Background Watchdogs\n(60s Hospital Escalation, Stale Telemetry)"]
        REST --> AlertEngine --> DispatchEngine
        AlertEngine --> WS
        DispatchEngine --> WS
        Watchdog --> DispatchEngine
        Watchdog --> WS
    end

    subgraph Data["F. Database (PostgreSQL + PostGIS on Supabase / Neon)"]
        DB[("Users, Patients, Contacts, Devices,\nHospitals, Ambulances, Cases,\nCase Events, Telemetry, Expenses")]
    end

    subgraph External["External Integrations"]
        Telegram["Telegram Bot API\n(Emergency Contact Alerts)"]
        OSRM["OSRM Routing + OSM / Leaflet\n(ETA & Turn-by-Turn Geometry)"]
    end

    WB_Queue -->|"HTTPS + X-Device-Key\n(Ack & Retry)"| REST
    PatientPWA <-->|"HTTPS + JWT / WSS"| Backend
    HospitalDash <-->|"HTTPS + JWT / WSS"| Backend
    DriverPWA <-->|"HTTPS + JWT / WSS"| Backend
    Backend <-->|"SQLAlchemy + GeoAlchemy2"| DB
    DispatchEngine -->|"Bot Notifications"| Telegram
    Clients -->|"Map Tiles & Routes"| OSRM
    DispatchEngine -->|"ETA Calculation"| OSRM
```

## 2.2 Emergency Case Lifecycle & Dispatch Flow

### Case State Machine

```mermaid
stateDiagram-v2
    [*] --> ALERT_RECEIVED : Wristband Impact / Manual SOS
    ALERT_RECEIVED --> HOSPITAL_NOTIFIED : Nearest Hospital Selected (PostGIS)
    ALERT_RECEIVED --> FALSE_ALARM : Cancelled by Patient / False Trigger
    HOSPITAL_NOTIFIED --> HOSPITAL_ACCEPTED : Hospital Accepts Case
    HOSPITAL_NOTIFIED --> HOSPITAL_NOTIFIED : 60s Watchdog Escalates to Next Hospital
    HOSPITAL_NOTIFIED --> FALSE_ALARM : Marked False Alarm
    HOSPITAL_ACCEPTED --> AMBULANCE_ASSIGNED : Nearest Available Ambulance Assigned
    AMBULANCE_ASSIGNED --> EN_ROUTE : Driver Starts Dispatch
    EN_ROUTE --> ARRIVED : Driver Reaches Patient Location
    ARRIVED --> AT_HOSPITAL : Patient Delivered to Hospital
    AT_HOSPITAL --> CLOSED : Treatment & Expenses Finalized
```

### Dispatch & Escalation Rules

1. **Ingest & Deduplicate**: Receive emergency event from a registered device (`X-Device-Key`) or Patient PWA (`JWT`). Validate payload and enforce idempotency via `event_id` so retries never create duplicate cases.
2. **Immediate Device Ack**: Return `200 OK` / `201 Created` with `ack_status: "ACKNOWLEDGED"` so the wristband stops retrying—**decoupled** from hospital acceptance.
3. **Location Resolution Priority**:
   - **Priority 1**: Wristband GPS fix (`gps_lat`, `gps_lng` from alert payload).
   - **Priority 2**: Patient PWA's last-known location (`patient_locations` latest record).
   - **Priority 3**: Registered home address (`patients.home_lat`, `patients.home_lng`).
4. **Hospital Selection & Escalation**: Query nearby hospitals using PostGIS `ST_DWithin` / `ST_Distance` ordered by distance and capacity. Notify the top hospital over WebSocket (`HOSPITAL_NOTIFIED`). An `asyncio` watchdog monitors `hospital_notified_at`; if unaccepted after **60 seconds**, it logs an escalation event and notifies the next nearest hospital.
5. **Ambulance Assignment & Telegram Alerts**: Upon `HOSPITAL_ACCEPTED`, assign the nearest available ambulance (PostGIS), notify the Driver PWA via WebSocket, and notify the patient's emergency contacts via **Telegram Bot API**.
6. **Audit Trail**: Every transition is recorded atomically in `case_events` with `actor_type`, `actor_id`, `from_status`, `to_status`, and `metadata`.

> **Simulation Boundary**: Initial hospital and ambulance records are seeded with realistic simulated data for development and clearly flagged with `is_simulated = true` in API responses and UI badges. MAX30102 heart-rate and SpO₂ fields are explicitly labelled `is_simulated` or `null` until physical sensor integration.

---

## 2.3 Recommended Repository & Folder Structure

A single monorepo keeps the API contract, shared TypeScript types, backend, frontend PWAs/dashboard, and future firmware aligned.

```text
csp-emergency-platform/
├── .env.example                    # Root environment template (no secrets)
├── .gitignore
├── README.md                       # Project overview & quickstart
├── docs/                           # Architecture, API contract, schema, design system
│   ├── 01-workspace-inspection.md
│   ├── 02-architecture-and-structure.md
│   ├── 03-database-schema.md
│   ├── 04-api-contract.md
│   ├── 05-websocket-spec.md
│   ├── 06-design-system.md
│   └── 07-milestones-and-risks.md
├── backend/                        # FastAPI application (Railway / Render)
│   ├── pyproject.toml
│   ├── alembic.ini
│   ├── alembic/
│   │   └── versions/
│   ├── app/
│   │   ├── main.py                 # FastAPI app, lifespan, asyncio watchdogs
│   │   ├── core/
│   │   │   ├── config.py           # Pydantic Settings (.env)
│   │   │   ├── security.py         # JWT, password hashing, RBAC, X-Device-Key
│   │   │   └── database.py         # Async SQLAlchemy + PostGIS session
│   │   ├── models/                 # SQLAlchemy ORM models
│   │   ├── schemas/                # Pydantic v2 request/response contracts
│   │   ├── api/
│   │   │   └── v1/
│   │   │       ├── router.py
│   │   │       ├── auth.py
│   │   │       ├── patients.py
│   │   │       ├── devices.py
│   │   │       ├── alerts.py
│   │   │       ├── hospitals.py
│   │   │       ├── ambulances.py
│   │   │       ├── cases.py
│   │   │       └── ws.py           # WebSocket endpoints
│   │   ├── services/
│   │   │   ├── alert_engine.py     # Validation, deduplication, location priority
│   │   │   ├── dispatch_engine.py  # PostGIS hospital & ambulance matching
│   │   │   ├── watchdog.py         # 60s escalation & stale-device tasks
│   │   │   ├── osrm_client.py      # Route & ETA calculation
│   │   │   ├── telegram_client.py  # Emergency contact notifications
│   │   │   └── ws_manager.py       # In-process WebSocket connection registry
│   │   └── seed/
│   │       └── dev_seed.py         # Simulated hospitals, ambulances, fake patients
│   └── tests/
├── frontend/                       # React + Vite + TS + Tailwind (Vercel)
│   ├── package.json
│   ├── vite.config.ts              # PWA manifest + proxy to /api/v1
│   ├── tailwind.config.ts          # Stitch design tokens
│   └── src/
│       ├── main.tsx
│       ├── shared/                 # Shared across all 3 role interfaces
│       │   ├── api/                # Typed /api/v1 client + WS hook
│       │   ├── types/              # Mirrors backend Pydantic schemas
│       │   ├── design/             # Design tokens, status badges, clinical UI primitives
│       │   └── maps/               # Reusable Leaflet + OSRM map components
│       ├── apps/
│       │   ├── patient/            # Patient & Family PWA views
│       │   ├── hospital/           # Hospital Desktop Dashboard views
│       │   └── driver/             # Driver PWA views
│       └── simulator/              # Software-only wristband event & vitals simulator UI
├── tools/
│   └── wristband_sim.py            # CLI hardware-independent wristband retry/queue simulator
└── firmware/                       # Future Phase: ESP32 Arduino / PlatformIO
    └── platformio.ini              # Placeholder for Phase 5 hardware integration
```
