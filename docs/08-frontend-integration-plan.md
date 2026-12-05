# 8. Frontend Integration Plan (Milestone 4 Pre-Implementation)

## 8.1 Frontend Workspace Inspection
- **`frontend/` directory:** Does **not** exist yet (`Test-Path frontend` → `False`). No pre-existing Vite, React, TypeScript, Tailwind, or frontend auth code was found.
- **Stitch MCP Project:** `CSP Emergency Response Platform` (`projects/15819102630629909400`) exists with design system `CSP Clinical Emergency Design System` (`assets/2239115943179235114`) applied and `0` screens generated yet.
- **Conclusion:** We will scaffold a single unified React + Vite + TypeScript + Tailwind CSS application in `d:\emer\frontend` without duplicating any existing project.

---

## 8.2 Proposed Frontend Folder Structure

```text
frontend/
├── index.html
├── package.json                    # React 18+, Vite, TS, Tailwind, Leaflet, React Router, Lucide
├── tsconfig.json
├── vite.config.ts                  # PWA manifest/service worker + dev proxy (/api/v1 -> FastAPI)
├── tailwind.config.ts              # Mapped to Stitch tokens (#0F4C81, semantic states, fonts)
└── src/
    ├── main.tsx
    ├── App.tsx                     # Root Router + AuthProvider + WebSocketProvider
    ├── shared/
    │   ├── api/
    │   │   ├── client.ts           # Fetch wrapper with Bearer JWT + ErrorResponse parsing
    │   │   ├── auth.ts             # /api/v1/auth/* calls
    │   │   ├── cases.ts            # /api/v1/cases/* calls
    │   │   ├── patients.ts         # /api/v1/patients/* & /alerts/sos calls
    │   │   ├── hospitals.ts        # /api/v1/hospitals/* calls
    │   │   ├── drivers.ts          # /api/v1/drivers/* calls
    │   │   └── devices.ts          # /api/v1/devices/* & /alerts/device (simulator)
    │   ├── ws/
    │   │   └── WebSocketProvider.tsx # Connects wss://.../api/v1/ws?token=..., auto-reconnects, dispatches typed events
    │   ├── auth/
    │   │   ├── AuthContext.tsx     # JWT storage, /auth/me hydration, logout
    │   │   └── ProtectedRoute.tsx  # Role guard (patient | hospital | driver | admin)
    │   ├── types/
    │   │   └── api.ts              # TypeScript interfaces mirroring backend Pydantic schemas
    │   ├── design/
    │   │   ├── StatusBadge.tsx     # Semantic badges (ALERT_RECEIVED..CLOSED, FALSE_ALARM)
    │   │   ├── SimulatedBadge.tsx  # Explicit "SIMULATED" pill for hospitals, ambulances, vitals, Haversine ETA
    │   │   ├── CaseTimeline.tsx    # Chronological case_events viewer
    │   │   └── AppShell.tsx        # Role-aware responsive shell (mobile PWA vs desktop command)
    │   └── maps/
    │       └── EmergencyMap.tsx    # Reusable Leaflet + OpenStreetMap + GeoJSON OSRM route layer
    ├── pages/
    │   └── auth/
    │       ├── LoginPage.tsx
    │       └── RegisterPage.tsx
    └── apps/
        ├── patient/                # Patient & Family Mobile PWA (/patient/*)
        │   ├── PatientHomePage.tsx         # SOS trigger, active case tracker, ambulance map
        │   ├── PatientHistoryPage.tsx      # Case history, timeline & expense breakdown
        │   ├── PatientProfilePage.tsx      # Medical profile & emergency contacts
        │   └── WristbandSimPage.tsx        # In-app simulated wristband trigger & telemetry
        ├── hospital/               # Hospital Desktop Dashboard (/hospital/*)
        │   ├── HospitalTriagePage.tsx      # Split-pane live alerts, 60s countdown, accept/decline, map
        │   └── HospitalCaseDetailPage.tsx  # Treatment notes, status closure, expense entry
        ├── driver/                 # Driver Mobile PWA (/driver/*)
        │   ├── DriverDispatchPage.tsx      # Active assignment, OSRM route map, status buttons
        │   └── DriverLocationControl.tsx   # Live GPS / simulated Guntur coordinate broadcaster
        └── admin/                  # Admin Operations Dashboard (/admin/*)
            └── AdminOverviewPage.tsx       # System-wide WS feed, escalation/unavailability monitor
```

---

## 8.3 Stitch Screen Inventory (To Generate via Stitch MCP in Milestone 4)

All screens will be generated inside `projects/15819102630629909400` using `assets/2239115943179235114`:

| # | Screen Name | Target Device | Role |
| :--- | :--- | :--- | :--- |
| 1 | `Auth - Clinical Sign In & Role Portal` | Mobile / Desktop | Shared |
| 2 | `Patient PWA - Home, SOS & Live Ambulance Tracker` | Mobile | `patient` |
| 3 | `Patient PWA - Medical Profile & Emergency Contacts` | Mobile | `patient` |
| 4 | `Patient PWA - Case History & Expenses` | Mobile | `patient` |
| 5 | `Hospital Dashboard - Real-Time Triage Queue & Map` | Desktop | `hospital` |
| 6 | `Hospital Dashboard - Case Management & Billing` | Desktop | `hospital` |
| 7 | `Driver PWA - Active Dispatch & OSRM Navigation` | Mobile | `driver` |
| 8 | `Admin Dashboard - Network Escalation & Fleet Monitor` | Desktop | `admin` |

---

## 8.4 Authentication & Role-Routing Plan

1. **Login / Registration:** `LoginPage` (`POST /api/v1/auth/login`) and `RegisterPage` (`POST /api/v1/auth/register` for `patient` or `driver`).
2. **Session Hydration:** On app boot, if a JWT exists in `localStorage` (`csp_access_token`), `AuthProvider` calls `GET /api/v1/auth/me` to hydrate `user` (`role`, `patient_id`, `hospital_id`, `ambulance_id`). On `401`, it clears the token and redirects to `/login`.
3. **Role-Based Home Redirects:**
   - `patient` → `/patient`
   - `hospital` → `/hospital`
   - `driver` → `/driver`
   - `admin` → `/admin`
4. **Route Guards:** `ProtectedRoute` checks `allowedRoles`; unauthorized access redirects to the user's own role home or shows a 403 notice.
5. **WebSocket Lifecycle:** `WebSocketProvider` opens `wss://<api>/api/v1/ws?token=<jwt>` when authenticated, responds to server `ping` heartbeats, reconnects with exponential backoff on drop, and triggers `GET` state reconciliation on reconnect.

---

## 8.5 Frontend Implementation Sequence

1. **Phase 4A — Stitch Screens & Project Scaffold:** Generate the 8 Stitch screens; initialize Vite + React + TS + Tailwind + Leaflet + React Router in `frontend/`.
2. **Phase 4B — Shared Core:** Implement `types/api.ts`, `api/client.ts`, `AuthContext.tsx`, `ProtectedRoute.tsx`, `WebSocketProvider.tsx`, `EmergencyMap.tsx`, and Stitch-aligned design primitives (`StatusBadge`, `SimulatedBadge`, `CaseTimeline`).
3. **Phase 4C — Patient & Family PWA:** Build `PatientHomePage` (manual SOS + live tracking + PWA GPS reporter), `PatientProfilePage`, `PatientHistoryPage`, and `WristbandSimPage`.
4. **Phase 4D — Hospital Desktop Dashboard:** Build `HospitalTriagePage` (live WS alerts, 60s response timer, Accept/Decline) and `HospitalCaseDetailPage` (status closure + INR expense entry).
5. **Phase 4E — Driver Mobile PWA:** Build `DriverDispatchPage` (OSRM GeoJSON route map, `EN_ROUTE` → `ARRIVED` → `AT_HOSPITAL` controls, live/simulated GPS publisher).
6. **Phase 4F — Admin Dashboard & Integration Verification:** Build `AdminOverviewPage` and run end-to-end verification across all roles.

---

## 8.6 Identified Backend Contract Gaps

Inspection of the actual FastAPI routes (`backend/app/api/v1/*.py`) identified **4 gaps** to review before/during Milestone 4:

| # | Gap | Impact | Recommended Resolution |
| :--- | :--- | :--- | :--- |
| 1 | **Admin list endpoints missing** (`GET /api/v1/admin/cases`, `/hospitals`, `/ambulances`) | Admin Dashboard can receive live `admin:all` WS events and inspect a known `case_id`, but cannot load an initial list of all cases/hospitals/ambulances on page load. | Approve adding read-only `GET /api/v1/admin/cases`, `/hospitals`, `/ambulances` (admin-only) before Phase 4F. |
| 2 | **Patient device list endpoint missing** (`GET /api/v1/devices/me`) | Patient PWA can register a new device (`POST /api/v1/devices/register`), but cannot list already-bound wristbands on reload. | Approve adding `GET /api/v1/devices/me` (`patient` role). |
| 3 | **Vitals snapshot omitted in `GET /api/v1/hospitals/me/alerts`** | `hospital.alert_created` WS event sends `vitals`, but `HospitalAlertSummary` does not include `vitals` on page refresh (workaround: read `cases/{id}/events`). | Optionally include latest `vitals` in `HospitalAlertSummary` or fetch via `/events`. |
| 4 | **Driver availability toggle missing** (`PATCH /api/v1/drivers/me/status`) | Drivers cannot toggle `AVAILABLE` ↔ `OFFLINE` between dispatches. | Optional enhancement; not blocking Milestone 4 prototype. |
