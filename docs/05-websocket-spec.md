# 5. WebSocket Event Specification

**Endpoint:** `wss://<host>/api/v1/ws`
**Authentication:** First-message handshake within **5 seconds** of connection upgrade (`{"type": "auth", "token": "<jwt_access_token>"}`). On success, the server joins authorized rooms and sends `{"event": "auth.ok"}`; on timeout or invalid/expired/inactive credentials, the server closes with `1008` (`WS_1008_POLICY_VIOLATION`).
**Implementation:** In-process FastAPI `ConnectionManager` (no Redis for prototype).
**Heartbeat:** Server sends `ping` every `25s`; client responds with `pong` (or disconnects after `60s` timeout). Reconnecting clients should fetch `GET /api/v1/cases/{case_id}` to reconcile any missed events.

---

## 5.1 Envelope Format

Every WebSocket message uses a uniform JSON envelope:

```json
{
  "event": "case.status_changed",
  "timestamp": "2026-12-03T06:02:15Z",
  "case_id": "c_99999999-9999-9999-9999-999999999999",
  "data": {}
}
```

## 5.2 Role-Based Room Subscriptions

Upon JWT validation during WebSocket handshake, the connection is automatically joined to authorized rooms only:
- **Patient (`role = patient`)**: `patient:{patient_id}`
- **Hospital (`role = hospital`)**: `hospital:{hospital_id}`
- **Driver (`role = driver`)**: `driver:{user_id}`
- **Admin (`role = admin`)**: `admin:all`

Clients cannot arbitrarily subscribe to another patient's or hospital's room.

---

## 5.3 Server-to-Client Events

### 1. `hospital.alert_created`
- **Target Room:** `hospital:{hospital_id}`
- **Trigger:** New case assigned to hospital (`HOSPITAL_NOTIFIED`) or escalated by 60s watchdog.
- **Payload (`data`):**
```json
{
  "case_code": "CSP-2026-0001",
  "trigger_type": "WRISTBAND_IMPACT",
  "patient": {
    "full_name": "Aarav Sharma",
    "blood_group": "O+",
    "allergies": "Penicillin"
  },
  "incident_location": { "lat": 12.9752, "lng": 77.6011, "source": "WRISTBAND_GPS" },
  "vitals": { "heart_rate_bpm": 118, "spo2_pct": 94.0, "is_simulated": true },
  "escalation_count": 0,
  "response_deadline_at": "2026-12-03T06:02:10Z"
}
```

### 2. `hospital.alert_escalated`
- **Target Room:** `hospital:{previous_hospital_id}` (notifies timeout) and `hospital:{next_hospital_id}` (via `hospital.alert_created`).
- **Payload (`data`):** `{ "case_code": "CSP-2026-0001", "reason": "60s response timeout" }`

### 3. `driver.dispatch_assigned`
- **Target Room:** `driver:{driver_user_id}`
- **Trigger:** Hospital accepts case and nearest available ambulance is assigned (`AMBULANCE_ASSIGNED`).
- **Payload (`data`):**
```json
{
  "case_code": "CSP-2026-0001",
  "ambulance_id": "a_22222222-2222-2222-2222-222222222222",
  "pickup": { "lat": 12.9752, "lng": 77.6011 },
  "hospital": {
    "id": "h_33333333-3333-3333-3333-333333333333",
    "name": "St. Martha's Clinical Center (Simulated)",
    "lat": 12.9690,
    "lng": 77.5960
  },
  "estimated_arrival_at": "2026-12-03T06:11:00Z"
}
```

### 4. `dispatch.ambulance_unavailable`
- **Target Rooms:** `hospital:{hospital_id}`, `admin:all`.
- **Trigger:** Hospital accepts a case (`HOSPITAL_ACCEPTED`), but no ambulance with `status = 'AVAILABLE'` is available.
- **Payload (`data`):**
```json
{
  "case_code": "CSP-2026-0001",
  "hospital_id": "h_33333333-3333-3333-3333-333333333333",
  "reason": "No available ambulance found in dispatch pool",
  "requires_manual_escalation": true
}
```

### 5. `case.status_changed`
- **Target Rooms:** `patient:{patient_id}`, `hospital:{hospital_id}`, `driver:{driver_user_id}` (if assigned), `admin:all`.
- **Trigger:** Any lifecycle transition (`ALERT_RECEIVED` through `CLOSED` or `FALSE_ALARM`).
- **Payload (`data`):**
```json
{
  "case_code": "CSP-2026-0001",
  "from_status": "AMBULANCE_ASSIGNED",
  "to_status": "EN_ROUTE",
  "actor_type": "DRIVER",
  "estimated_arrival_at": "2026-12-03T06:10:30Z"
}
```

### 5. `ambulance.location_updated`
- **Target Rooms:** `patient:{patient_id}` (for active case), `hospital:{hospital_id}`, `admin:all`.
- **Trigger:** `POST /api/v1/drivers/me/location` while ambulance has an active case.
- **Payload (`data`):**
```json
{
  "ambulance_id": "a_22222222-2222-2222-2222-222222222222",
  "lat": 12.9710,
  "lng": 77.5985,
  "heading_deg": 45.0,
  "speed_kmh": 42.5,
  "estimated_arrival_at": "2026-12-03T06:10:15Z"
}
```

### 6. `case.expense_added`
- **Target Rooms:** `patient:{patient_id}`, `hospital:{hospital_id}`.
- **Trigger:** `POST /api/v1/cases/{case_id}/expenses`.
- **Payload (`data`):** `{ "expense_id": "...", "category": "EMERGENCY_TRIAGE", "amount_cents": 250000, "currency": "INR" }`
