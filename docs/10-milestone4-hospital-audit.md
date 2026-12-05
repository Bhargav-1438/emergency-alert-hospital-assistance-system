# 10. Milestone 4 — Hospital Dashboard & Shared Foundation Audit

**Audit Date:** 2026-12-05  
**Scope:** Shared frontend foundation (`auth/`, `api/`, `ws/`, `maps/`, `design/`), `pages/auth/`, `apps/hospital/`, and corresponding FastAPI endpoints.

---

## Summary Matrix

| Area | Status | Notes |
| :--- | :--- | :--- |
| 1. Authentication & Authorization | **PASS** (1 defect fixed) | Mid-session `401` now clears token and resets `AuthContext` |
| 2. WebSocket Reliability | **PASS** (1 defect fixed) | Added `ws.reconnected` sync; 60s timer uses server `hospital_notified_at` |
| 3. Hospital Dashboard Integration | **PASS** | All endpoints, payloads, RBAC, and error states match FastAPI |
| 4. Map & Simulated-Data Integrity | **PASS** (1 defect fixed) | Fixed `SimulatedBadge` when `vitals === null`; no fabricated vitals |
| 5. Stitch Design Comparison | **PASS** (minor layout diffs) | Matches Clinical Navy `#0F4C81`, typography, and split-pane hierarchy |

---

## Detailed Findings & Corrections

### 1. Authentication & Authorization — **PASS**
- **Inspected:** `frontend/src/shared/api/client.ts`, `frontend/src/shared/api/auth.ts`, `frontend/src/shared/auth/AuthContext.tsx`, `frontend/src/shared/auth/ProtectedRoute.tsx`, `frontend/src/pages/auth/LoginPage.tsx`, `backend/app/api/v1/auth.py`, `backend/app/api/deps.py`.
- **Verified:**
  - `POST /api/v1/auth/login`, `POST /api/v1/auth/register`, and `GET /api/v1/auth/me` match the backend `AuthResponse` / `UserSummary` contracts.
  - `ProtectedRoute` enforces `allowedRoles` client-side, while backend `require_roles(...)` and `hospital_id` / `_authorize_case_access` checks enforce security server-side.
- **Defect Found & Fixed:** Mid-session `401` responses in `apiRequest` previously threw `ApiError` without clearing an expired JWT from `localStorage`. Updated `client.ts` to clear `csp_access_token` and dispatch `csp:unauthorized`, and `AuthContext.tsx` to clear `user` on that event.

### 2. WebSocket Reliability — **PASS**
- **Inspected:** `frontend/src/shared/ws/WebSocketProvider.tsx`, `frontend/src/apps/hospital/HospitalTriagePage.tsx`, `frontend/src/apps/hospital/HospitalCaseDetailPage.tsx`, `backend/app/api/v1/ws.py`.
- **Verified:**
  - Connects to `/api/v1/ws?token=...`, responds `pong` to `ping`, reconnects with exponential backoff (`1s`–`10s`), and surfaces live `Connected` / `Reconnecting` status in `AppShell.tsx`.
  - Queue updates call `loadAlerts()` (`GET /api/v1/hospitals/me/alerts`), replacing state cleanly so duplicate events cannot create duplicate queue rows.
  - The 60-second countdown uses the server-provided `hospital_notified_at` timestamp (`new Date(notifiedAt).getTime() + 60_000 - nowMs`), not a fresh 60s timer per render or reconnect.
- **Defect Found & Fixed:** Reconnecting after a temporary drop did not trigger state reconciliation. Updated `WebSocketProvider.tsx` to emit a synthetic `ws.reconnected` event on reconnect `onopen`, and subscribed `HospitalTriagePage.tsx` and `HospitalCaseDetailPage.tsx` to refresh data.

### 3. Hospital Dashboard Integration — **PASS**
- **Inspected:** `frontend/src/shared/api/hospitals.ts`, `frontend/src/shared/api/cases.ts`, `frontend/src/apps/hospital/HospitalTriagePage.tsx`, `frontend/src/apps/hospital/HospitalCaseDetailPage.tsx`, `backend/app/api/v1/hospitals.py`, `backend/app/api/v1/cases.py`.
- **Traced Endpoints:**
  - `GET /api/v1/hospitals/me/alerts` → `HospitalAlertSummary[]`
  - `POST /api/v1/hospitals/cases/{case_id}/accept` → `HospitalAcceptResponse` (renders `dispatch_warning` banner if `ambulance === null`)
  - `POST /api/v1/hospitals/cases/{case_id}/decline` → `HospitalDeclineResponse`
  - `GET /api/v1/cases/{case_id}`, `/events`, `/expenses` → `CaseDetailResponse`, `CaseEventResponse[]`, `CaseExpenseResponse[]`
  - `POST /api/v1/cases/{case_id}/expenses` → `CaseExpenseResponse` (`INR` default, `amount_cents`)
  - `PATCH /api/v1/hospitals/cases/{case_id}/status` → `HospitalAcceptResponse` (`CLOSED` / `FALSE_ALARM`)

### 4. Map & Simulated-Data Integrity — **PASS**
- **Inspected:** `frontend/src/shared/maps/EmergencyMap.tsx`, `HospitalTriagePage.tsx`, `HospitalCaseDetailPage.tsx`.
- **Verified:**
  - `EmergencyMap.tsx` uses `L.circleMarker` (no broken Vite asset icons) and fits bounds safely when markers are present.
  - Missing vitals (`null`) render `—` rather than fabricated measurements.
  - Simulated hospitals and ambulances render `SimulatedBadge`.
- **Defect Found & Fixed:** `HospitalTriagePage.tsx` previously defaulted `selected.vitals?.is_simulated ?? true`, showing `SIMULATED` even when `vitals === null` (e.g., manual SOS). Changed to `selected.vitals?.is_simulated && <SimulatedBadge />`.

### 5. Stitch Design Comparison — **PASS**
- **Compared Screens:** `Hospital Desktop Triage Dashboard` (`cad748df98cf453e9bb28faeefd4f967`) and `Hospital Case Details & Billing` (`b6708287826c4763a51dd98b168a4715`).
- **Minor Mismatches Noted (Intentional / Contract-Aligned):**
  1. Triage map shows the incident marker only (`HospitalAlertSummary` does not include the hospital's own `lat`/`lng`).
  2. `HospitalCaseDetailPage.tsx` submits clinical `notes` with `Close Case` / `Mark False Alarm` rather than a standalone "Save Notes" button, because `PATCH /api/v1/hospitals/cases/{id}/status` requires a `status` transition.

---

## Remaining Backend Contract Gaps & Known Limitations
1. **Standalone Notes Endpoint:** No `PATCH /api/v1/hospitals/cases/{case_id}/notes` endpoint exists without changing `status`.
2. **Hospital Coordinates in `HospitalAlertSummary`:** Adding `hospital_lat` / `hospital_lng` would allow rendering both the patient and hospital pins on the Triage map.
3. **OSRM/Haversine Distinction on `CaseDetailResponse`:** `route_source` and `is_simulated_eta` are currently returned on driver endpoints and `ambulance.location_updated` WS events, not on `GET /api/v1/cases/{case_id}`.
4. **Live Browser Verification:** Frontend checks verified TypeScript compilation and Vite production bundling; interactive browser E2E testing against a running Uvicorn + Vite dev server is deferred until all role screens are ready.

---

## Verification Commands & Exit Codes

| Check | Command | Exit Code | Result |
| :--- | :--- | :---: | :--- |
| Backend Lint | `cd backend; .\.venv\Scripts\ruff.exe check app tests ..\tools\wristband_sim.py` | `0` | `All checks passed!` |
| Backend Tests | `cd backend; .\.venv\Scripts\pytest.exe -v` | `0` | `23 passed, 2 warnings in 112.56s` |
| Frontend Typecheck | `cd frontend; npm run typecheck` | `0` | `tsc --noEmit` passed |
| Frontend Build | `cd frontend; npm run build` | `0` | `vite build` succeeded (`dist/` in `14.49s`) |
