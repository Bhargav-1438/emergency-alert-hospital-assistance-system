# 12. Milestone 4 — Phase 3: Patient & Family PWA Implementation Report

**Date:** 2026-12-05  
**Stitch References:** Project `15819102630629909400` / Design System `2239115943179235114`  
- Home & Emergency SOS: `86dac690e6404bc1b2f3b718cee22e87`
- Live Tracking & Case History: `0f58088e928c488e8a77f8e365b6a580`
- Medical Profile & Emergency Contacts: `95d87a70c34f4a228f6a497407a6ac60`

---

## 1. Implemented Screens & Components

- **[PatientHomePage.tsx](file:///d:/emer/frontend/src/apps/patient/PatientHomePage.tsx)** (`/patient`) — All Clear vs Active Emergency banner, browser GPS sync, bound wristband summary (`GET /api/v1/devices/me`), Manual SOS button, live `EmergencyMap`, and pre-arrival False Alarm cancellation.
- **[PatientHistoryPage.tsx](file:///d:/emer/frontend/src/apps/patient/PatientHistoryPage.tsx)** (`/patient/history`) — Authorized emergency case list, live `EmergencyMap`, chronological `CaseTimeline`, and itemized `INR` expense summary.
- **[PatientProfilePage.tsx](file:///d:/emer/frontend/src/apps/patient/PatientProfilePage.tsx)** (`/patient/profile`) — Medical profile editor (`PUT /api/v1/patients/me`), emergency contact add/delete (`POST`/`DELETE /api/v1/patients/me/contacts`), and wristband registration (`POST /api/v1/devices/register` with one-time `device_api_key` display).
- **[PatientNav.tsx](file:///d:/emer/frontend/src/apps/patient/PatientNav.tsx)** — Mobile bottom navigation (`Home`, `History`, `Profile`).
- **[patients.ts](file:///d:/emer/frontend/src/shared/api/patients.ts)**, **[cases.ts](file:///d:/emer/frontend/src/shared/api/cases.ts)**, **[api.ts](file:///d:/emer/frontend/src/shared/types/api.ts)**, and **[App.tsx](file:///d:/emer/frontend/src/App.tsx)**.

---

## 2. Stitch Design Comparison

- **Matches:** Mobile-first (`max-w-lg`) clinical layout, emerald `#059669` All Clear banner, crimson `#DC2626` Manual SOS action, `SIMULATED` badges for wristbands/hospitals/ambulances, Leaflet tracking map, `case_events` timeline, and `INR` expense ledger.
- **Intentional Contract-Aligned Differences:**
  - The bottom navigation bar has 3 tabs (`Home`, `History`, `Profile`); the in-app Wristband Simulator tab is deferred to Milestone 5.
  - Emergency contacts support Add (`POST`) and Remove (`DELETE`), matching the backend API (no `PUT /contacts/{id}` endpoint exists).

---

## 3. API Endpoints & Payloads Used

| Action | Method & Endpoint |
| :--- | :--- |
| Load / update medical profile | `GET /api/v1/patients/me`, `PUT /api/v1/patients/me` |
| List / add / remove contacts | `GET /api/v1/patients/me/contacts`, `POST /api/v1/patients/me/contacts`, `DELETE /api/v1/patients/me/contacts/{id}` |
| Sync PWA GPS location | `POST /api/v1/patients/me/location` |
| Submit Manual SOS | `POST /api/v1/alerts/sos` (`{ event_id, lat?, lng?, notes? }` → `AlertAckResponse`) |
| Cancel pre-arrival case | `POST /api/v1/cases/{case_id}/cancel` |
| Case history, events, expenses | `GET /api/v1/patients/me/cases`, `GET /api/v1/cases/{id}/events`, `GET /api/v1/cases/{id}/expenses` |
| List / register wristbands | `GET /api/v1/devices/me`, `POST /api/v1/devices/register` |

---

## 4. SOS Submission, Location Permission & WebSocket Behavior

- **Duplicate Prevention:** `PatientHomePage.tsx` generates a single `event_id` (`sos_<uuid>`) stored in `pendingEventIdRef` for the active SOS attempt and disables the SOS button while `sosBusy` is `true`. Confirmation is displayed **only** after the backend returns `ack_status === "ACKNOWLEDGED"`.
- **Browser Geolocation:** `navigator.geolocation.getCurrentPosition` requests permission explicitly. Denied or unavailable GPS is communicated inline and falls back to backend `PWA_LAST_KNOWN` / `HOME_ADDRESS` resolution without fabricating coordinates.
- **WebSocket & Reconnect:** Subscribes to `case.status_changed`, `ambulance.location_updated`, `case.expense_added`, and `ws.reconnected` to keep tracking, timeline, and expenses synchronized.

---

## 5. Verification Results

| Check | Command | Exit Code | Result |
| :--- | :--- | :---: | :--- |
| Backend Ruff | `cd backend; .\.venv\Scripts\ruff.exe check app tests ..\tools\wristband_sim.py` | `0` | `All checks passed!` |
| Backend Pytest | `cd backend; .\.venv\Scripts\pytest.exe -v` | `0` | `23 passed, 2 warnings in 89.59s` |
| Frontend Typecheck | `cd frontend; npm run typecheck` | `0` | `tsc --noEmit` passed |
| Frontend Build | `cd frontend; npm run build` | `0` | `vite build` succeeded (`dist/` in `7.71s`) |

---

## 6. Known Limitations & Remaining Work

1. **Admin Dashboard (`/admin/*`):** Remains a placeholder pending your review.
2. **In-App Wristband Simulator & Live Mobile Browser E2E:** Deferred to Milestone 5.
