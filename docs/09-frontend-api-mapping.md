# 9. Frontend-to-Backend API Mapping

Every endpoint, method, payload, and WebSocket event below is mapped directly from the implemented FastAPI backend (`backend/app/api/v1/*.py`) and schemas (`backend/app/schemas/*.py`).

---

## 9.1 Shared Authentication Screens

### Login & Registration (`LoginPage`, `RegisterPage`)
- **Endpoints:**
  - `POST /api/v1/auth/login` (Public)
  - `POST /api/v1/auth/register` (Public; `role` must be `patient` or `driver`)
  - `GET /api/v1/auth/me` (`Bearer` any role — session hydration)
- **Payloads:**
  - Login Request: `{ email, password }`
  - Register Request: `{ email, password, full_name, phone, role }`
  - Auth Response: `{ user: { id, email, full_name, phone, role, hospital_id, patient_id, ambulance_id }, access_token, token_type }`
- **WS Events:** None before login; opens `/api/v1/ws?token=<jwt>` after login.
- **States:**
  - *Loading:* Disabled submit button + spinner.
  - *Empty:* N/A.
  - *Success:* Store JWT, hydrate `AuthContext`, route to role home.
  - *Error:* `401` invalid credentials / `409` duplicate email / `422` validation details rendered inline from `error.message`.

---

## 9.2 Patient & Family PWA (`/patient/*`)

### 1. Home, SOS & Live Tracker (`PatientHomePage`)
- **Endpoints:**
  - `GET /api/v1/patients/me/cases` (`Bearer`, `patient`) — load active case (`status` not in `CLOSED`, `FALSE_ALARM`)
  - `POST /api/v1/alerts/sos` (`Bearer`, `patient`) — Request: `{ event_id, lat?, lng?, notes? }` → Response (`201`/`200`): `{ ack_status, deduplicated, case_id, case_code, case_status, location_source, trigger_type }`
  - `POST /api/v1/patients/me/location` (`Bearer`, `patient`) — Request: `{ lat, lng, accuracy_m?, recorded_at? }` → Response (`201`): `{ id, recorded_at }`
  - `POST /api/v1/cases/{case_id}/cancel` (`Bearer`, `patient`) — marks `FALSE_ALARM`
- **WS Events Consumed (`patient:{patient_id}`):**
  - `case.status_changed` → updates status badge & ETA live
  - `ambulance.location_updated` → moves ambulance marker on `EmergencyMap` + updates `is_simulated` / `route_source` badges
- **States:**
  - *Loading:* Skeleton status card + map placeholder.
  - *Empty (No active case):* "All Clear" normal state card (`#059669`) + prominent Manual SOS button + location sync indicator.
  - *Success (Active case):* Critical/Warning banner, `CaseDetailResponse` summary, Leaflet map with patient pin + ambulance pin + hospital pin (`SIMULATED` badge when `is_simulated = true`), and Cancel button (disabled once `ARRIVED`/`AT_HOSPITAL`/`CLOSED`).
  - *Error:* `422` missing location prompt asking user to enable GPS or set home address; `409` if case already arrived.

### 2. Profile & Emergency Contacts (`PatientProfilePage`)
- **Endpoints:**
  - `GET /api/v1/patients/me` & `PUT /api/v1/patients/me` (`Bearer`, `patient`)
    - Response/Update fields: `date_of_birth`, `blood_group`, `allergies`, `medical_conditions`, `home_address`, `home_lat`, `home_lng`
  - `GET /api/v1/patients/me/contacts` (`Bearer`, `patient`)
  - `POST /api/v1/patients/me/contacts` (`Bearer`, `patient`) — `{ name, relationship, phone, telegram_chat_id?, priority_order }`
  - `DELETE /api/v1/patients/me/contacts/{contact_id}` (`Bearer`, `patient`)
  - `POST /api/v1/devices/register` (`Bearer`, `patient`) — `{ device_uid, firmware_version }` → displays one-time `device_api_key`
- **WS Events:** None.
- **States:** Loading form skeleton; empty contacts prompt; inline `422` validation for `blood_group` / coordinates.

### 3. Case History, Timeline & Expenses (`PatientHistoryPage`)
- **Endpoints:**
  - `GET /api/v1/patients/me/cases` (`Bearer`, `patient`)
  - `GET /api/v1/cases/{case_id}/events` (`Bearer`, `patient`)
  - `GET /api/v1/cases/{case_id}/expenses` (`Bearer`, `patient`)
- **WS Events Consumed:** `case.status_changed`, `case.expense_added` (refreshes expense list in `INR`).
- **States:** Loading list; empty "No emergency history recorded"; expandable timeline + itemized `amount_cents / 100` `INR` table.

### 4. In-App Wristband Simulator (`WristbandSimPage`)
- **Endpoints:**
  - `POST /api/v1/devices/{device_uid}/telemetry` (`X-Device-Key`) — `{ recorded_at, accel_magnitude_g, is_immobile, heart_rate_bpm, spo2_pct, vitals_is_simulated: true, gps_lat, gps_lng, battery_pct }`
  - `POST /api/v1/alerts/device` (`X-Device-Key`) — `{ event_id, device_uid, triggered_at, impact_g, immobility_seconds, heart_rate_bpm, spo2_pct, vitals_is_simulated: true, gps_lat, gps_lng }`
  - `GET /api/v1/devices/{device_uid}/active-case` (`X-Device-Key`)
- **States:** Explicit `SIMULATED HARDWARE` banner; displays retry queue & `ack_status: "ACKNOWLEDGED"` vs hospital status sync.

---

## 9.3 Hospital Desktop Dashboard (`/hospital/*`)

### 1. Real-Time Triage Queue (`HospitalTriagePage`)
- **Endpoints:**
  - `GET /api/v1/hospitals/me/alerts?status=...` (`Bearer`, `hospital`) — returns `HospitalAlertSummary[]` (`case_id`, `case_code`, `status`, `trigger_type`, `location_source`, `incident_lat`, `incident_lng`, `hospital_notified_at`, `escalation_count`, `patient`, `hospital_is_simulated`)
  - `POST /api/v1/hospitals/cases/{case_id}/accept` (`Bearer`, `hospital`) → returns `{ case_id, case_code, status, ambulance, dispatch_warning, estimated_arrival_at }`
  - `POST /api/v1/hospitals/cases/{case_id}/decline` (`Bearer`, `hospital`) — `{ reason }` → returns `{ case_id, case_code, status, escalated_to_hospital_id, escalated_to_hospital_name }`
- **WS Events Consumed (`hospital:{hospital_id}`):**
  - `hospital.alert_created` (plays alert indicator, inserts into queue, starts 60s countdown to `response_deadline_at`)
  - `hospital.alert_escalated` (marks case timed-out/escalated away)
  - `dispatch.ambulance_unavailable` (shows critical escalation banner if no ambulance available)
  - `ambulance.location_updated`, `case.status_changed`
- **States:**
  - *Loading:* Split-pane skeleton.
  - *Empty:* "No active incoming alerts" + `SIMULATED HOSPITAL` indicator.
  - *Success:* Live triage queue + Leaflet map + Accept/Decline actions; shows `dispatch_warning` if `ambulance === null`.
  - *Error:* `409` conflict if case already escalated/accepted.

### 2. Case Management & Billing (`HospitalCaseDetailPage`)
- **Endpoints:**
  - `GET /api/v1/cases/{case_id}` (`Bearer`, `hospital`)
  - `GET /api/v1/cases/{case_id}/events` (`Bearer`, `hospital`)
  - `PATCH /api/v1/hospitals/cases/{case_id}/status` (`Bearer`, `hospital`) — `{ status: "CLOSED" | "FALSE_ALARM", notes? }`
  - `GET /api/v1/cases/{case_id}/expenses` & `POST /api/v1/cases/{case_id}/expenses` (`Bearer`, `hospital`) — `{ category, description, amount_cents, currency: "INR" }`
- **WS Events Consumed:** `case.status_changed`, `ambulance.location_updated`, `case.expense_added`.

---

## 9.4 Driver Mobile PWA (`/driver/*`)

### Active Dispatch & Navigation (`DriverDispatchPage`)
- **Endpoints:**
  - `GET /api/v1/drivers/me/assignment` (`Bearer`, `driver`) → `{ has_assignment, ambulance_id, vehicle_number, ambulance_status, ambulance_is_simulated, case_id, case_code, case_status, pickup, hospital_name, hospital_location, route: { distance_meters, duration_seconds, eta_at, geometry_geojson, route_source, is_simulated_eta } }`
  - `POST /api/v1/drivers/me/location` (`Bearer`, `driver`) — `{ lat, lng, heading_deg?, speed_kmh?, is_simulated }`
  - `PATCH /api/v1/drivers/me/cases/{case_id}/status` (`Bearer`, `driver`) — `{ status: "EN_ROUTE" | "ARRIVED" | "AT_HOSPITAL" }`
- **WS Events Consumed (`driver:{user_id}`):**
  - `driver.dispatch_assigned` (refreshes assignment & route)
  - `case.status_changed` (reflects `FALSE_ALARM` cancellation immediately)
- **States:**
  - *Loading:* Full-screen status placeholder.
  - *Empty (`has_assignment: false`):* "Standby — Ambulance Available" (`vehicle_number`, `SIMULATED` badge).
  - *Success:* Full-bleed Leaflet map with OSRM `geometry_geojson` polyline (`OSRM` vs `HAVERSINE_FALLBACK` badge), single large primary action button (`Start En Route` → `Mark Arrived` → `Arrived at Hospital`), and GPS simulator/browser geolocation toggle.
  - *Error:* `409` invalid transition, `403` unassigned case.

---

## 9.5 Admin Operations Dashboard (`/admin/*`)

### Network & Escalation Monitor (`AdminOverviewPage`)
- **Endpoints (Currently Available):**
  - `GET /api/v1/cases/{case_id}`, `GET /api/v1/cases/{case_id}/events`, `GET /api/v1/cases/{case_id}/expenses` (`Bearer`, `admin`)
  - *Note:* Initial list loading requires approving the Gap 1 admin list endpoints (`GET /api/v1/admin/cases`, `/hospitals`, `/ambulances`) in `docs/08-frontend-integration-plan.md`.
- **WS Events Consumed (`admin:all`):**
  - `case.status_changed`
  - `dispatch.ambulance_unavailable`
  - `ambulance.location_updated`
- **States:** Live event stream table, escalation/unavailability alert banner, and case lookup drawer.
