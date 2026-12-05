# 15. Milestone 5 — Phase 2: End-to-End QA Report

**QA Date:** 2026-12-05  
**Target Database:** Supabase `CSP-Emergency-Response` (`cdyqkugoygtpfpjkaqgt`)  
**Safety Mode:** `TELEGRAM_DRY_RUN=true`, `TELEGRAM_BOT_TOKEN` unset; all hospitals/ambulances/vitals explicitly simulated.

---

## 1. Git & `.env` Safety Verification

- **Git Initialization:** Initialized repository in `d:\emer\.git` (`git init`). Nothing staged or committed.
- **`.env` Ignore Check:** `git check-ignore -v .env` → `.gitignore:4:*.env .env` (exit code `0`).
- **Environment Flags:** `DB_PROJECT_MATCH: True` (`cdyqkugoygtpfpjkaqgt`), `TELEGRAM_DRY_RUN: true`, `HAS_TG_TOKEN: False`. No secrets printed or committed.

---

## 2. E2E Test Matrix Results (16 / 16 PASS)

| # | Scenario | Endpoint / Function Tested | Actual Result | Status |
| :-: | :--- | :--- | :--- | :---: |
| 1 | Wristband emergency | `POST /api/v1/alerts/device` | `201`, `ack_status: ACKNOWLEDGED`, `HOSPITAL_NOTIFIED`, 2 `case_events` | **PASS** |
| 2 | Manual patient SOS | `POST /api/v1/alerts/sos` | `201`, `MANUAL_SOS`, `HOSPITAL_NOTIFIED` | **PASS** |
| 3 | Duplicate event (incl. 5× concurrent) | `POST /api/v1/alerts/device` | `1 × 201` + `4 × 200`, `deduplicated: true`, 1 DB row | **PASS** |
| 4 | Hospital acceptance | `POST /api/v1/hospitals/cases/{id}/accept` | `200`, `AMBULANCE_ASSIGNED`, unit `DISPATCHED` | **PASS** |
| 5 | Hospital decline & escalation | `POST /api/v1/hospitals/cases/{id}/decline` | `200`, excludes declining hospital, notifies next | **PASS** |
| 6 | All hospitals unavailable | `find_nearest_hospital` / decline exhaustion | Reverts to `ALERT_RECEIVED` (`hospital_id = null`), never lost | **PASS** |
| 7 | No ambulance available | `POST /api/v1/hospitals/cases/{id}/accept` (all `OFFLINE`) | `200`, `HOSPITAL_ACCEPTED`, `ambulance: null`, `dispatch_warning` | **PASS** |
| 8 | Driver status transitions | `PATCH /api/v1/drivers/me/cases/{id}/status` | `200` for `EN_ROUTE → ARRIVED → AT_HOSPITAL` + `case_events` | **PASS** |
| 9 | Driver GPS updates | `POST /api/v1/drivers/me/location` | `200`, `is_simulated` preserved, ETA recalculated | **PASS** |
| 10 | Patient cancellation | `POST /api/v1/cases/{id}/cancel` | `200`, `FALSE_ALARM`, ambulance freed | **PASS** |
| 11 | Watchdog timeout | `escalate_timed_out_cases()` (concurrent sessions) | `sum(counts) == 1`, `escalation_count == 1`, `SYSTEM_WATCHDOG` logged | **PASS** |
| 12 | WebSocket connect & reconnect | `WS /api/v1/ws?token=...` | Connects with real JWT, receives/sends, reconnects cleanly | **PASS** |
| 13 | Unauthorized role access | Cross-role requests + invalid `X-Device-Key` | `401` invalid device; `403` cross-role (`patient`/`hospital`/`driver`) | **PASS** |
| 14 | Missing GPS coordinates | `resolve_patient_location()` (no GPS/PWA/home) | `422 Unprocessable Entity`; fallback `PWA_LAST_KNOWN` & `HOME_ADDRESS` verified | **PASS** |
| 15 | Missing / simulated vitals | `POST /alerts/device` & `GET /hospitals/me/alerts` | `null` and `vitals_is_simulated: true` preserved without fabrication | **PASS** |
| 16 | Expense creation & retrieval | `POST` & `GET /api/v1/cases/{id}/expenses` | `201` (`INR`), `200` patient, `403` driver, `422` negative amount | **PASS** |

---

## 3. Defects Found & Fixed During E2E QA

1. **Simulator Fail-Fast on `4xx` ([wristband_sim.py](file:///d:/emer/tools/wristband_sim.py)):**
   - Added `NonRetryableAlertError` and updated `flush_alert_queue()` to fail fast on `400 <= status_code < 500` (`401`, `422`) while continuing to retry transient `5xx` and network errors until `ACKNOWLEDGED`.
   - Verified in `test_simulator_retryable_503_vs_non_retryable_4xx` (`503 → 201` took 2 calls; `401` and `422` stopped after 1 call).
2. **`EmailStr` Rejecting `.local` Demo Accounts ([auth.py](file:///d:/emer/backend/app/schemas/auth.py)):**
   - `test_e2e_websocket_live_broadcast_and_reconnect` uncovered that `pydantic.EmailStr` (`email-validator`) rejected `@sim.csp.local` seeded accounts with `422 Unprocessable Entity`.
   - Replaced `EmailStr` with `EmailField` (`Annotated[str, Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)]`), unblocking login for all seeded demo accounts.

---

## 4. Regression & Live Integration Results

| Check | Command | Exit Code | Result |
| :--- | :--- | :---: | :--- |
| Backend Ruff | `cd backend; .\.venv\Scripts\ruff.exe check app tests ..\tools\wristband_sim.py` | `0` | `All checks passed!` |
| Backend Pytest | `cd backend; .\.venv\Scripts\pytest.exe -v` | `0` | **`28 passed, 2 warnings in 95.93s`** |
| Frontend Typecheck | `cd frontend; npm run typecheck` | `0` | `tsc --noEmit` passed |
| Frontend Build | `cd frontend; npm run build` | `0` | `vite build` succeeded (`dist/` in `8.44s`) |
| Live Uvicorn + Vite Smoke | `Start-Process uvicorn` + `npm run dev` + `/health` & `/auth/login` | `0` | `PROXY_HEALTH=ok LOGIN_ROLE=hospital VITE_HTML=200` |

---

## 5. Remaining Risks & Limitations

1. **Simulated Hardware & Fleet:** Hospitals, ambulances, MAX30102 vitals, and Haversine fallback ETAs are simulated; physical ESP32 hardware (Milestone 6) and real-world GPS field trials have not been executed.
2. **In-Memory Simulator Queue:** `WristbandSimulator.pending_queue` remains in-memory per process; disk-backed JSON queue persistence is deferred unless required.
3. **Single-Worker Prototype Constraint:** In-process WebSocket rooms and `asyncio` watchdog assume `uvicorn --workers 1` for prototype deployment.
