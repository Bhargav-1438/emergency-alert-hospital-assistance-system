# 14. Milestone 5 — Phase 1: System-Wide Integration Test Plan

**Inspection Date:** 2026-12-05  
**Scope:** Full-stack inspection of FastAPI backend (`30` OpenAPI paths + `/api/v1/ws`), Supabase PostgreSQL + PostGIS (`cdyqkugoygtpfpjkaqgt`, `11` tables), `tools/wristband_sim.py`, and unified `frontend/` React + Vite + TypeScript + Tailwind application. No production code was modified during this inspection.

---

## 1. End-to-End Emergency Workflow Map

| Step | Actor | Action & Endpoint | DB Records | WebSocket Events |
| :---: | :--- | :--- | :--- | :--- |
| 1 | Wristband / Patient | `POST /api/v1/alerts/device` (`X-Device-Key`) or `POST /api/v1/alerts/sos` (`Bearer patient`) | `cases` (`ALERT_RECEIVED`) | — |
| 2 | Backend | Validate auth, check `cases.source_event_id` uniqueness, resolve 3-tier location (`WRISTBAND_GPS` → `PWA_LAST_KNOWN` → `HOME_ADDRESS`) | `devices.last_seen_at` updated | — |
| 3 | Backend | PostGIS `ST_Distance` selects nearest accepting hospital (`available_er_beds > 0`); commit before ACK | `cases.status = HOSPITAL_NOTIFIED`, `case_events` (`ALERT_RECEIVED`, `HOSPITAL_NOTIFIED`) | `hospital.alert_created` → `hospital:{id}`; `case.status_changed` → `patient:{id}`, `hospital:{id}`, `admin:all` |
| 4 | Hospital | `GET /api/v1/hospitals/me/alerts` + WS `hospital.alert_created`; 60s countdown from `hospital_notified_at` | Read-only | Consumes `hospital.alert_created` |
| 5 | Hospital | `POST /api/v1/hospitals/cases/{id}/accept` or `.../decline` | See Steps 6–7 | See Steps 6–7 |
| 6 | Hospital (Decline) / Watchdog | Appends `hospital_id` to `rejected_hospital_ids`, selects next nearest eligible hospital (or `ALERT_RECEIVED` if exhausted) | `cases.hospital_id`, `escalation_count`, `case_events` | `hospital.alert_escalated`, `hospital.alert_created`, `case.status_changed` |
| 7 | Hospital (Accept) | Transitions `HOSPITAL_NOTIFIED → HOSPITAL_ACCEPTED`, auto-assigns nearest `AVAILABLE` ambulance, computes OSRM/Haversine ETA, triggers non-blocking Telegram | `cases.status = AMBULANCE_ASSIGNED`, `ambulances.status = DISPATCHED`, `case_events` | `driver.dispatch_assigned` → `driver:{uid}`; `case.status_changed`; or `dispatch.ambulance_unavailable` if none |
| 8 | Driver | `GET /api/v1/drivers/me/assignment` + WS `driver.dispatch_assigned` | Read-only | Consumes `driver.dispatch_assigned` |
| 9 | Driver | `POST /api/v1/drivers/me/location` (`is_simulated: false` for real GPS) & `PATCH /api/v1/drivers/me/cases/{id}/status` (`EN_ROUTE` → `ARRIVED` → `AT_HOSPITAL`) | `ambulances.current_location`, `ambulances.status`, `cases.status`, `cases.estimated_arrival_at`, `case_events` | `ambulance.location_updated`, `case.status_changed` |
| 10 | Patient | `GET /api/v1/patients/me/cases`, `/cases/{id}/events`, `/cases/{id}/expenses` + WS live updates | Read-only (or `POST /cases/{id}/cancel` → `FALSE_ALARM`) | Consumes `case.status_changed`, `ambulance.location_updated`, `case.expense_added` |
| 11 | Admin | `GET /api/v1/admin/cases`, `/hospitals`, `/ambulances` + WS `admin:all` | Read-only | Consumes `case.status_changed`, `ambulance.location_updated`, `dispatch.ambulance_unavailable` |
| 12 | Hospital | `POST /api/v1/cases/{id}/expenses` (`INR`) & `PATCH /api/v1/hospitals/cases/{id}/status` (`CLOSED` / `FALSE_ALARM`) | `case_expenses`, `cases.status = CLOSED`, `cases.closed_at`, `ambulances.status = AVAILABLE`, `case_events` | `case.expense_added`, `case.status_changed` |

---

## 2. Role Permission Matrix

| Capability / Endpoint Group | `patient` | `hospital` | `driver` | `admin` | `device` (`X-Device-Key`) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `/api/v1/alerts/device`, `/devices/{uid}/telemetry`, `/active-case` | — | — | — | — | **Allow** |
| `/api/v1/alerts/sos`, `/patients/me/*`, `/devices/me`, `/cases/{id}/cancel` | **Allow (own)** | 403 | 403 | 403 | — |
| `/api/v1/hospitals/me/alerts`, `/hospitals/cases/{id}/accept\|decline\|status` | 403 | **Allow (own hospital)** | 403 | 403 | — |
| `/api/v1/drivers/me/*` | 403 | 403 | **Allow (own unit)** | 403 | — |
| `/api/v1/cases/{id}`, `/cases/{id}/events` | **Own case** | **Assigned** | **Assigned** | **All** | — |
| `/api/v1/cases/{id}/expenses` (`GET`) | **Own case** | **Assigned** | **403** | **All** | — |
| `/api/v1/cases/{id}/expenses` (`POST`) | 403 | **Assigned** | 403 | **All** | — |
| `/api/v1/admin/cases`, `/hospitals`, `/ambulances` | 403 | 403 | 403 | **All** | — |
| `/api/v1/ws?token=...` | `patient:{pid}` | `hospital:{hid}` | `driver:{uid}` | `admin:all` | — |

---

## 3. E2E Test Matrix (16 Scenarios)

| # | Scenario | Setup | Action | Expected DB Changes | Expected API Result | Expected WS Events |
| :-: | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | Wristband emergency | Seeded `WB-GNT-SIM-001` | `POST /alerts/device` with `gps_lat`/`lng` | 1 `cases` (`HOSPITAL_NOTIFIED`), 2 `case_events` | `201`, `ack_status: ACKNOWLEDGED`, `deduplicated: false` | `hospital.alert_created`, `case.status_changed` |
| 2 | Manual patient SOS | Authenticated `patient` + GPS/home | `POST /alerts/sos` | 1 `cases` (`MANUAL_SOS`), 2 `case_events` | `201`, `ack_status: ACKNOWLEDGED` | `hospital.alert_created`, `case.status_changed` |
| 3 | Duplicate event | Same `event_id` submitted twice | Repeat `POST /alerts/device` (or concurrent) | Still 1 `cases` row | `200`, `deduplicated: true`, same `case_id` | No duplicate alert |
| 4 | Hospital acceptance | Case in `HOSPITAL_NOTIFIED` | `POST /hospitals/cases/{id}/accept` | `AMBULANCE_ASSIGNED`, ambulance `DISPATCHED`, `case_events` | `200`, `ambulance` populated, ETA set | `driver.dispatch_assigned`, `case.status_changed` |
| 5 | Hospital decline & escalation | Case in `HOSPITAL_NOTIFIED` | `POST /hospitals/cases/{id}/decline` | `rejected_hospital_ids` updated, new `hospital_id` | `200`, `escalated_to_hospital_id` set | `hospital.alert_escalated`, `hospital.alert_created` |
| 6 | All hospitals unavailable | All hospitals declined or 0 beds | Decline last hospital / submit alert | `hospital_id = NULL`, `status = ALERT_RECEIVED` | `200` / `201`, `escalation_exhausted` event | `case.status_changed` → `patient`, `admin:all` |
| 7 | No ambulance available | All ambulances `DISPATCHED`/`OFFLINE` | Hospital accepts case | `status = HOSPITAL_ACCEPTED`, failure `case_events` | `200`, `ambulance: null`, `dispatch_warning` | `dispatch.ambulance_unavailable` → `hospital`, `admin:all` |
| 8 | Driver status transitions | Assigned driver (`AMBULANCE_ASSIGNED`) | `PATCH /drivers/me/cases/{id}/status` (`EN_ROUTE`→`ARRIVED`→`AT_HOSPITAL`) | `cases.status` & `ambulances.status` updated + `case_events` | `200` each valid step; `409` invalid | `case.status_changed` |
| 9 | Driver GPS updates | Assigned driver | `POST /drivers/me/location` | `ambulances.current_location` & `estimated_arrival_at` updated | `200`, `route_source` & `is_simulated_eta` | `ambulance.location_updated` |
| 10 | Patient cancellation | Pre-arrival active case | `POST /cases/{id}/cancel` | `status = FALSE_ALARM`, ambulance freed to `AVAILABLE` | `200`; `409` if `ARRIVED`+ | `case.status_changed` |
| 11 | Watchdog timeout | `hospital_notified_at` > 60s ago | `escalate_timed_out_cases()` | `escalation_count + 1`, next hospital notified | Escalates once (`FOR UPDATE SKIP LOCKED`) | `hospital.alert_escalated`, `hospital.alert_created` |
| 12 | WS disconnect & reconnect | Active WS client | Drop socket, reconnect | None | `ws.reconnected` triggers `GET` refresh | Re-syncs missed state |
| 13 | Unauthorized role access | Cross-role tokens | Patient hits `/admin/*`, driver hits `/expenses`, etc. | None | `403 Forbidden` | None |
| 14 | Missing GPS coordinates | Patient with no GPS, no PWA loc, no home loc | `POST /alerts/device` or `/sos` without coords | No case created | `422 Unprocessable Entity` | None |
| 15 | Missing / simulated vitals | `heart_rate_bpm: null` or `vitals_is_simulated: true` | `POST /devices/{uid}/telemetry` & `/alerts/device` | Stored in `device_telemetry` / `case_events` | `202` / `201`, `vitals_is_simulated: true` | Hospital alert preserves `null` / `SIMULATED` |
| 16 | Expense creation & retrieval | Hospital creates `INR` expense | `POST` & `GET /cases/{id}/expenses` | `case_expenses` row (`amount_cents >= 0`, `INR`) | `201` hospital, `200` patient, `403` driver, `422` negative | `case.expense_added` |

---

## 4. Wristband Simulator Findings (`tools/wristband_sim.py`)

- **Verified:** Authenticates via `X-Device-Key`, generates unique `event_id` (`sim_{device_uid}_{uuid}`), queues offline alerts in `pending_queue`, retries until `ack_status == "ACKNOWLEDGED"`, explicitly sets `vitals_is_simulated: true`, and supports `sync_active_case()`.
- **Issues Identified (For Phase 2 Refinement, Not Yet Modified):**
  1. **Non-retryable `4xx` handling:** `flush_alert_queue()` currently retries `max_retries` times even on `401 Unauthorized` or `422 Unprocessable Entity`; it should stop retrying immediately on `4xx` client/auth errors.
  2. **In-memory queue:** `pending_queue` is in-memory per Python process rather than persisted to a local JSON file across CLI restarts.

---

## 5. Environment & Security Findings

- **`.env` Safety:** `.env` exists locally (`TELEGRAM_DRY_RUN=true`, `TELEGRAM_BOT_TOKEN` empty, `DATABASE_URL_SYNC` points to `cdyqkugoygtpfpjkaqgt`) and is listed in `.gitignore`. **Note:** `d:\emer` is not yet initialized as a Git repository (`git check-ignore` returned `not a git repository`); initialize Git before pushing anywhere.
- **Notification & Routing Safety:** Telegram defaults to safe `TELEGRAM_DRY_RUN=true`; OSRM falls back cleanly to Haversine `40 km/h` (`is_simulated_eta: true`).

---

## 6. Recommended Phase 2 Execution Order

1. Refine `tools/wristband_sim.py` (fail-fast on `4xx`, optional JSON queue persistence) if approved.
2. Run automated backend integration & regression suite (`pytest -v` covering all 16 E2E matrix scenarios, including a new `test_milestone5_e2e.py` for full lifecycle + simulator retry).
3. Run live Uvicorn + Vite smoke verification across all 4 role UIs (Login, Hospital, Driver, Patient, Admin) and verify zero console/runtime errors.
4. Run final `ruff check`, `npm run typecheck`, `npm run build`, and document results.
