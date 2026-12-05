# 4. REST API Contract (`/api/v1`)

**Base URL:** `/api/v1`  
**Content-Type:** `application/json`  
**Timestamps:** ISO-8601 UTC (`2026-12-03T06:00:00Z`)  

---

## 4.1 Authentication & Error Envelope

### Auth Schemes
1. **User JWT (`Authorization: Bearer <access_token>`)**: Required for Patient PWA, Hospital Dashboard, Driver PWA, and Admin endpoints. Claims include `sub` (user UUID), `role` (`patient | hospital | driver | admin`), and `hospital_id` (if `hospital`).
2. **Device API Key (`X-Device-Key: <raw_device_secret>`)**: Required for Smart Wristband / Simulator endpoints. Verified against `devices.api_key_hash`.

### Standard Error Response
All `4xx` / `5xx` responses follow a uniform envelope:
```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Human-readable summary of the error.",
    "details": [
      { "field": "gps_lat", "issue": "must be between -90 and 90" }
    ],
    "request_id": "req_9f8a7b6c"
  }
}
```
Common HTTP status codes: `400` Bad Request, `401` Unauthorized, `403` Forbidden (RBAC violation), `404` Not Found, `409` Conflict (invalid state transition), `422` Unprocessable Entity (Pydantic validation), `502` Bad Gateway (upstream OSRM/Telegram failure, non-fatal where applicable).

---

## 4.2 Auth Endpoints

### `POST /api/v1/auth/register`
- **Auth:** Public (creates `patient` or `driver`; `hospital` and `admin` require admin provisioning).
- **Request:**
```json
{
  "email": "aarav.sharma@example.com",
  "password": "StrongPassword!123",
  "full_name": "Aarav Sharma",
  "phone": "+919876543210",
  "role": "patient"
}
```
- **Response (`201 Created`):**
```json
{
  "user": {
    "id": "u_11111111-1111-1111-1111-111111111111",
    "email": "aarav.sharma@example.com",
    "full_name": "Aarav Sharma",
    "role": "patient"
  },
  "access_token": "eyJhbGciOi...",
  "token_type": "bearer"
}
```

### `POST /api/v1/auth/login`
- **Auth:** Public
- **Request:** `{ "email": "aarav.sharma@example.com", "password": "StrongPassword!123" }`
- **Response (`200 OK`):** Same structure as `/auth/register`.

### `GET /api/v1/auth/me`
- **Auth:** `Bearer` (any role)
- **Response (`200 OK`):** Returns current user profile, `role`, and linked `patient_id` / `hospital_id` / `ambulance_id`.

---

## 4.3 Patient Profile, Contacts & Location

### `GET /api/v1/patients/me` & `PUT /api/v1/patients/me`
- **Auth:** `Bearer` (`patient`)
- **Validation:** `blood_group` in `A+,A-,B+,B-,AB+,AB-,O+,O-`; `home_lat` in `[-90, 90]`, `home_lng` in `[-180, 180]`.
- **PUT Request:**
```json
{
  "date_of_birth": "1994-05-18",
  "blood_group": "O+",
  "allergies": "Penicillin",
  "medical_conditions": "Mild asthma",
  "home_address": "42 MG Road, Bengaluru 560001",
  "home_lat": 12.9716,
  "home_lng": 77.5946
}
```

### `GET /api/v1/patients/me/contacts` & `POST /api/v1/patients/me/contacts`
- **Auth:** `Bearer` (`patient`)
- **POST Request:**
```json
{
  "name": "Priya Sharma",
  "relationship": "Spouse",
  "phone": "+919811122233",
  "telegram_chat_id": "123456789",
  "priority_order": 1
}
```
- **DELETE `/api/v1/patients/me/contacts/{contact_id}`**: Removes contact (`204 No Content`).

### `POST /api/v1/patients/me/location`
- **Auth:** `Bearer` (`patient`)
- **Purpose:** Stores Patient PWA's last-known GPS fix (Priority-2 fallback if wristband GPS is unavailable).
- **Request:**
```json
{
  "lat": 12.9752,
  "lng": 77.6011,
  "accuracy_m": 18.5,
  "recorded_at": "2026-12-03T06:00:00Z"
}
```
- **Response (`201 Created`):** `{ "id": 4021, "recorded_at": "2026-12-03T06:00:00Z" }`

---

## 4.4 Device Registration, Telemetry & Wristband Protocol

> **Critical Semantic Separation:**
> 1. **Device Receipt Ack** (`POST /api/v1/alerts/device` -> `ack_status: "ACKNOWLEDGED"`): Tells the wristband the backend has durably persisted the alert so the wristband **stops retrying**.
> 2. **Hospital Acceptance** (`POST /api/v1/hospitals/cases/{case_id}/accept`): A clinical decision by a hospital staff member.
> 3. **Device Status Sync** (`GET /api/v1/devices/{device_uid}/active-case`): Lets the wristband fetch subsequent case updates (e.g., `HOSPITAL_ACCEPTED`, `AMBULANCE_ASSIGNED`, `FALSE_ALARM`) to update local LED/buzzer state.

### `POST /api/v1/devices/register`
- **Auth:** `Bearer` (`patient` or `admin`)
- **Request:** `{ "device_uid": "WB-ESP32-001", "firmware_version": "sim-0.1" }`
- **Response (`201 Created`):** Returns `device_uid` and **one-time plaintext `device_api_key`** (never retrievable again).

### `POST /api/v1/devices/{device_uid}/telemetry`
- **Auth:** `X-Device-Key` (must match `device_uid`)
- **Validation:** `heart_rate_bpm` (`25..250` or `null`), `spo2_pct` (`50..100` or `null`), `vitals_is_simulated` (`boolean`, required).
- **Request:**
```json
{
  "recorded_at": "2026-12-03T06:01:00Z",
  "accel_magnitude_g": 1.02,
  "is_immobile": false,
  "heart_rate_bpm": null,
  "spo2_pct": null,
  "vitals_is_simulated": true,
  "gps_lat": 12.9752,
  "gps_lng": 77.6011,
  "battery_pct": 84
}
```
- **Response (`202 Accepted`):** `{ "status": "RECORDED", "device_uid": "WB-ESP32-001" }`

### `GET /api/v1/devices/{device_uid}/active-case`
- **Auth:** `X-Device-Key`
- **Purpose:** Allows wristband to check subsequent case lifecycle status after an alert was acknowledged.
- **Response (`200 OK`):**
```json
{
  "has_active_case": true,
  "case_id": "c_99999999-9999-9999-9999-999999999999",
  "case_code": "CSP-2026-0001",
  "status": "AMBULANCE_ASSIGNED",
  "hospital_name": "St. Martha's Clinical Center (Simulated)",
  "estimated_arrival_at": "2026-12-03T06:11:00Z"
}
```

---

## 4.5 Emergency Alert Submission & Deduplication

### `POST /api/v1/alerts/device`
- **Auth:** `X-Device-Key`
- **Validation:** `event_id` required (UUID or `device_uid:epoch_ms`, max 128 chars); `impact_g >= 0`; optional `gps_lat`/`gps_lng`.
- **Request:**
```json
{
  "event_id": "evt_wb001_1796277660000",
  "device_uid": "WB-ESP32-001",
  "triggered_at": "2026-12-03T06:01:10Z",
  "impact_g": 4.85,
  "immobility_seconds": 15,
  "heart_rate_bpm": 118,
  "spo2_pct": 94.0,
  "vitals_is_simulated": true,
  "gps_lat": 12.9752,
  "gps_lng": 77.6011
}
```
- **First-Time Response (`201 Created`):**
```json
{
  "ack_status": "ACKNOWLEDGED",
  "deduplicated": false,
  "case_id": "c_99999999-9999-9999-9999-999999999999",
  "case_code": "CSP-2026-0001",
  "case_status": "HOSPITAL_NOTIFIED",
  "location_source": "WRISTBAND_GPS"
}
```
- **Retry / Duplicate `event_id` Response (`200 OK`):**
  Returns `ack_status: "ACKNOWLEDGED"`, `"deduplicated": true`, and the existing `case_id` / `case_status` without creating a second case.

### `POST /api/v1/alerts/sos`
- **Auth:** `Bearer` (`patient`)
- **Purpose:** Manual SOS from Patient & Family PWA.
- **Request:** `{ "event_id": "sos_uuid_123", "lat": 12.9752, "lng": 77.6011, "notes": "Severe chest pain" }`
- **Response (`201 Created` / `200 OK` if deduplicated):** Same acknowledgement envelope as `/alerts/device`.

---

## 4.6 Hospital Operations

### `GET /api/v1/hospitals/me/alerts`
- **Auth:** `Bearer` (`hospital`)
- **Query Params:** `?status=HOSPITAL_NOTIFIED,HOSPITAL_ACCEPTED,EN_ROUTE`
- **Response (`200 OK`):** List of cases assigned/notified to the authenticated user's `hospital_id`, including patient triage info (blood group, allergies, conditions), `incident_location`, `location_source`, `escalation_count`, `hospital_notified_at`, and `is_simulated` flags.

### `POST /api/v1/hospitals/cases/{case_id}/accept`
- **Auth:** `Bearer` (`hospital`)
- **Precondition:** `case.status == 'HOSPITAL_NOTIFIED'` and `case.hospital_id == current_user.hospital_id`.
- **Action:** Transitions `HOSPITAL_NOTIFIED -> HOSPITAL_ACCEPTED`, then automatically queries PostGIS for the nearest available ambulance (`status = 'AVAILABLE'`). If found, transitions `HOSPITAL_ACCEPTED -> AMBULANCE_ASSIGNED` and triggers Telegram notifications. If **no ambulance is available**, the case remains in `HOSPITAL_ACCEPTED`, a failure event is recorded in `case_events`, and `dispatch.ambulance_unavailable` is broadcast to `hospital:{hospital_id}` and `admin:all` for visible escalation.
- **Response (`200 OK`):** Updated case summary with assigned `ambulance` (or `null` + `dispatch_warning` if none available) and `estimated_arrival_at`.

### `POST /api/v1/hospitals/cases/{case_id}/decline`
- **Auth:** `Bearer` (`hospital`)
- **Request:** `{ "reason": "ER at full capacity" }`
- **Action:** Adds `hospital_id` to `rejected_hospital_ids`, logs `case_events`, and immediately escalates to the next nearest hospital.

### `PATCH /api/v1/hospitals/cases/{case_id}/status`
- **Auth:** `Bearer` (`hospital`)
- **Request:** `{ "status": "CLOSED", "notes": "Patient stabilized and admitted." }`
- **Validation:** Only valid transitions (`AT_HOSPITAL -> CLOSED`, or `FALSE_ALARM` from pre-arrival states).

---

## 4.7 Ambulance & Driver Operations

### `GET /api/v1/drivers/me/assignment`
- **Auth:** `Bearer` (`driver`)
- **Response (`200 OK`):** Active assigned case (if any), patient pickup coordinates, destination hospital coordinates, and OSRM route geometry + ETA.

### `POST /api/v1/drivers/me/location`
- **Auth:** `Bearer` (`driver`)
- **Request:** `{ "lat": 12.9680, "lng": 77.5990, "heading_deg": 45.0, "speed_kmh": 42.5 }`
- **Action:** Updates `ambulances.current_location`, recalculates OSRM ETA if assigned to an active case, and broadcasts `ambulance.location_updated` over WebSocket.

### `PATCH /api/v1/drivers/me/cases/{case_id}/status`
- **Auth:** `Bearer` (`driver`)
- **Request:** `{ "status": "EN_ROUTE" }` (Allowed transitions: `AMBULANCE_ASSIGNED -> EN_ROUTE -> ARRIVED -> AT_HOSPITAL`).
- **Action:** Updates both `cases.status` and `ambulances.status`, records `case_events`, and broadcasts via WebSocket.

---

## 4.8 Case Tracking, Timeline & Expenses

### `GET /api/v1/cases/{case_id}`
- **Auth:** `Bearer` (RBAC: `patient` only if own case; `hospital` only if assigned/notified hospital; `driver` only if assigned ambulance; `admin` any).
- **Response (`200 OK`):** Full case details, current status, hospital info, ambulance info + live location, and `is_simulated` indicators.

### `GET /api/v1/cases/{case_id}/events`
- **Auth:** `Bearer` (same RBAC as `GET /cases/{case_id}`)
- **Response (`200 OK`):** Chronological list of `case_events` (`from_status`, `to_status`, `actor_type`, `message`, `created_at`).

### `POST /api/v1/cases/{case_id}/cancel`
- **Auth:** `Bearer` (`patient`)
- **Action:** Marks case `FALSE_ALARM` if not yet `ARRIVED` / `AT_HOSPITAL` / `CLOSED`.

### `GET /api/v1/cases/{case_id}/expenses`
- **Auth:** `Bearer` (`patient`, `hospital`, `admin` with case access; `driver` is **denied** `403`).

### `POST /api/v1/cases/{case_id}/expenses`
- **Auth:** `Bearer` (`hospital` assigned to case, or `admin`)
- **Request:**
```json
{
  "category": "EMERGENCY_TRIAGE",
  "description": "Trauma stabilization & IV fluids",
  "amount_cents": 250000,
  "currency": "INR"
}
```
- **Response (`201 Created`):** Created expense record.
