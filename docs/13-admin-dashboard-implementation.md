# 13. Milestone 4 — Phase 4: Admin Operations Dashboard Implementation Report

**Date:** 2026-12-05  
**Stitch Reference:** Project `15819102630629909400` / Design System `2239115943179235114` / Screen `0f6f064faf3f459db71676b73912690f` (`Admin Operations Desktop Dashboard`)

---

## 1. Implemented Screens & Components

- **[AdminOverviewPage.tsx](file:///d:/emer/frontend/src/apps/admin/AdminOverviewPage.tsx)** (`/admin/*`) — Desktop-first (`lg:grid-cols-12`, responsive tablet/mobile stacking) operations dashboard protected by `ProtectedRoute(allowedRoles=["admin"])` in [App.tsx](file:///d:/emer/frontend/src/App.tsx).
- **[admin.ts](file:///d:/emer/frontend/src/shared/api/admin.ts)** & **[api.ts](file:///d:/emer/frontend/src/shared/types/api.ts)** — Typed admin API client (`fetchAdminCases`, `fetchAdminHospitals`, `fetchAdminAmbulances`) matching `backend/app/schemas/admin.py` and `cases.py`.
- Reuses `AppShell`, `StatusBadge`, `SimulatedBadge`, `CaseTimeline`, `EmergencyMap`, and `WebSocketProvider`.

---

## 2. Stitch Design Comparison

- **Matches:** Deep Clinical Navy `#0F4C81` header with `SIMULATED` indicator and live WebSocket status, 4-card KPI row (`Active Cases`, `Hospitals`, `Ambulance Fleet`, `Total Escalations`), split-pane cases table + audit timeline on the left, and Guntur network map + hospital/ambulance fleet cards + live WebSocket event stream on the right.
- **Intentional Contract-Aligned Notes:**
  - Read-only monitoring only; no admin mutation endpoints exist in the backend, so none were fabricated in the UI.
  - Client-side search and status filtering are applied to the full list returned by `GET /api/v1/admin/cases` (which has no server-side pagination/filter query parameters).

---

## 3. Endpoints, Metrics Logic & Monitoring Behavior

| Endpoint | Role | Usage |
| :--- | :--- | :--- |
| `GET /api/v1/admin/cases` | `admin` | Populates cases table, active/critical KPIs, escalation sum, and incident pins |
| `GET /api/v1/admin/hospitals` | `admin` | Populates hospital list, accepting/ER bed KPIs, and navy map pins |
| `GET /api/v1/admin/ambulances` | `admin` | Populates ambulance fleet list, `AVAILABLE` KPI, and green/amber map pins (only when `current_lat`/`current_lng` are non-null) |
| `GET /api/v1/cases/{case_id}/events` | `admin` | Populates the selected case's chronological `CaseTimeline` |

- **Metrics Calculation:** All 4 KPIs are derived strictly from the fetched arrays without fabricated totals.
- **Simulated vs. Real Data:** Seeded Guntur hospitals and ambulances render `SimulatedBadge` (`is_simulated === true`); ambulances with `null` GPS render `"No GPS"` and are omitted from the map rather than given fake coordinates.

---

## 4. WebSocket & RBAC Verification

- **WebSocket (`admin:all`):** Subscribes to `case.status_changed`, `ambulance.location_updated`, `dispatch.ambulance_unavailable` (surfaces an alert banner), and `ws.reconnected` (re-fetches all 3 admin lists). Incoming stream entries are deduplicated by `${event}:${case_id}:${timestamp}` and capped at 30 items.
- **RBAC:** Protected client-side via `ProtectedRoute(allowedRoles=["admin"])` and server-side via `require_roles(UserRole.ADMIN)` (verified in `test_admin_list_endpoints_and_rbac`, where `patient` receives `403 Forbidden`).

---

## 5. Verification Results

| Check | Command | Exit Code | Result |
| :--- | :--- | :---: | :--- |
| Backend Ruff | `cd backend; .\.venv\Scripts\ruff.exe check app tests ..\tools\wristband_sim.py` | `0` | `All checks passed!` |
| Backend Pytest | `cd backend; .\.venv\Scripts\pytest.exe -v` | `0` | `23 passed, 2 warnings in 88.62s` |
| Frontend Typecheck | `cd frontend; npm run typecheck` | `0` | `tsc --noEmit` passed |
| Frontend Build | `cd frontend; npm run build` | `0` | `vite build` succeeded (`dist/` in `8.59s`) |

---

## 6. Known Limitations & Remaining Work

1. **Server-Side Pagination:** `GET /api/v1/admin/cases` returns all cases; server-side pagination/filtering can be added later if case volume grows.
2. **Milestone 5 (Next):** Hardware-independent E2E QA (`tools/wristband_sim.py` + in-app simulator panel + full interactive browser verification across all 4 roles).
