# 7. Development Milestones, Risks & Decisions Requiring Approval

## 7.1 Development Milestones & Module Dependencies

```mermaid
flowchart LR
    M1["M1: Foundation & DB\n(Repo, .env, PostGIS, Alembic, Auth)"] --> M2["M2: Core Alert & Dispatch\n(Device Ack, Dedupe, PostGIS, 60s Watchdog)"]
    M2 --> M3["M3: Real-Time & Integrations\n(WebSockets, OSRM, Telegram Bot)"]
    M3 --> M4["M4: Stitch UI & 3 Role Apps\n(Patient PWA, Hospital Dash, Driver PWA)"]
    M4 --> M5["M5: Wristband Simulator & E2E QA\n(Offline Queue/Retry CLI + Full Flow Test)"]
    M5 -.->|"Future Phase"| M6["M6: Physical ESP32 Firmware\n(PlatformIO, MPU6050, MAX30102, GPS)"]
```

### Milestone Breakdown

| Milestone | Scope & Deliverables | Depends On |
| :--- | :--- | :--- |
| **M1: Foundation & Database** | Monorepo scaffold, `.env.example`, FastAPI core, PostgreSQL+PostGIS schema, Alembic migrations, seeded simulated hospitals/ambulances/fake patients, JWT + RBAC + `X-Device-Key` auth. | Approval of this plan |
| **M2: Alert & Dispatch Engine** | `/alerts/device` & `/alerts/sos` with `event_id` deduplication, 3-tier location resolution, PostGIS nearest-hospital & nearest-ambulance queries, `case_events` audit log, `asyncio` 60s escalation watchdog. | M1 |
| **M3: Real-Time & External Services** | In-process WebSocket `ConnectionManager`, OSRM route/ETA client with fallback, Telegram Bot API notifier, hospital accept/decline, driver status & GPS endpoints, expense endpoints. | M2 |
| **M4: Stitch Screens & Frontend Apps** | Generate Stitch UI designs from `assets/2239115943179235114`; build shared React+Vite+TS+Tailwind primitives, Leaflet+OSRM maps, Patient/Family PWA, Hospital Dashboard, and Driver PWA. | M3 + API Contract |
| **M5: Hardware-Independent E2E Verification** | `tools/wristband_sim.py` (offline alarm + queue/retry until ack), in-app simulator panel, automated pytest + end-to-end flow tests (`ALERT_RECEIVED` -> `CLOSED` & `FALSE_ALARM`). | M4 |
| **M6: Physical ESP32 Firmware (Later)** | PlatformIO Arduino firmware for ESP32 + MPU6050 + MAX30102 + GPS + buzzer/vibration/cancel button targeting the exact `/api/v1/alerts/device` & `/telemetry` contract. | M5 + Hardware |

---

## 7.2 Key Risks & Mitigations

| Risk | Impact | Mitigation |
| :--- | :--- | :--- |
| **In-process WebSocket & Watchdog state** (no Redis) | Single-worker FastAPI required; scaling to >1 worker would split WS rooms and duplicate watchdogs. | Run `uvicorn` with `workers=1` for the prototype; keep `ConnectionManager` behind a clean interface for future Redis Pub/Sub swap. |
| **Public OSRM demo server rate limits / downtime** | Route geometry or ETA calculation fails during live demo. | Add a `5s` timeout + Haversine speed-based ETA fallback (`40 km/h` urban average) so dispatch never blocks on OSRM. |
| **Telegram Bot API unreachable or unconfigured** | Emergency contact notification fails. | Treat Telegram delivery as non-blocking (`asyncio.create_task`), log delivery status in `case_events.metadata`, and allow dry-run mode when `TELEGRAM_BOT_TOKEN` is unset. |
| **Hospital 60s escalation loop exhaustion** | All nearby simulated hospitals decline or time out. | Track `rejected_hospital_ids`; if exhausted, keep case open in `ALERT_RECEIVED` / `ESCALATION_EXHAUSTED` state, notify `admin:all` via WS, and allow manual override. |
| **Simulated vitals/capacity mistaken for real data** | Clinical/safety confusion during evaluation. | Enforce `is_simulated = true` in DB & API schemas and render `SIMULATED` badges in all UI views. |

---

## 7.3 Assumptions

1. **Prototype Deployment**: Single-instance FastAPI on Railway/Render (`workers=1`), React/Vite static + PWA on Vercel, PostgreSQL + PostGIS on Supabase or Neon.
2. **Fake Data Only**: All patients, hospitals, and ambulances in development/staging are synthetic.
3. **Device Key Provisioning**: Wristbands are registered via Patient/Admin UI (`POST /api/v1/devices/register`) and flashed/configured with `device_uid` + `X-Device-Key`.
4. **Currency**: Expense amounts use integer minor units (`amount_cents`) defaulting to `INR` (configurable per deployment).

---

## 7.4 Decisions Requiring Your Approval

Before I begin Milestone 1 (scaffolding & implementation), please confirm:

1. **Repository & Folder Structure**: Do you approve the monorepo layout (`backend/`, `frontend/`, `tools/`, `firmware/`, `docs/`) in `d:\emer`?
2. **API Contract & Ack Separation**: Do you approve `/api/v1` with the explicit 3-way separation between:
   - Wristband receipt ack (`ack_status: "ACKNOWLEDGED"`),
   - Hospital clinical acceptance (`/hospitals/cases/{case_id}/accept`), and
   - Device status sync (`GET /devices/{device_uid}/active-case`)?
3. **Database & PostGIS Schema**: Do you approve the 11-table PostgreSQL + PostGIS schema (`SRID 4326` geography)?
4. **Ambulance Dispatch Timing**: Should ambulance assignment happen **automatically upon `HOSPITAL_ACCEPTED`** (as drafted in Section 4.6), or should the hospital manually pick an ambulance from a list?
5. **Default Currency & City Seed Data**: Should simulated hospitals/ambulances be seeded around a specific city (e.g., Bengaluru) with `INR` currency, or another region/currency?
6. **Design Direction**: Do you approve the Stitch design system (`#0F4C81` Clinical Navy + Emerald/Amber/Crimson semantic states, `Plus Jakarta Sans` + `Inter` + `IBM Plex Sans`) before we generate screens in Milestone 4?
