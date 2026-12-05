# 3. Database Schema & Entity Relationships

**Engine:** PostgreSQL 15+ with **PostGIS** extension (`CREATE EXTENSION IF NOT EXISTS postgis;`)  
**ORM / Migrations:** SQLAlchemy 2.x (async) + GeoAlchemy2 + Alembic  
**Spatial Reference System:** `SRID 4326` (`geography(Point, 4326)` for accurate meter-based distance queries via `ST_Distance` and `ST_DWithin`).

## 3.1 Entity Relationship Diagram

```mermaid
erDiagram
    USERS ||--o| PATIENTS : "has profile"
    USERS ||--o| AMBULANCES : "drives"
    USERS ||--o| HOSPITALS : "staffs (hospital_admin)"
    PATIENTS ||--o{ EMERGENCY_CONTACTS : "notifies"
    PATIENTS ||--o{ DEVICES : "wears"
    PATIENTS ||--o{ PATIENT_LOCATIONS : "reports"
    PATIENTS ||--o{ CASES : "subject of"
    DEVICES ||--o{ DEVICE_TELEMETRY : "streams"
    DEVICES ||--o{ CASES : "triggers"
    HOSPITALS ||--o{ AMBULANCES : "operates"
    HOSPITALS ||--o{ CASES : "assigned to"
    AMBULANCES ||--o{ CASES : "dispatched to"
    CASES ||--o{ CASE_EVENTS : "logs"
    CASES ||--o{ CASE_EXPENSES : "incurs"
```

## 3.2 Core Tables

### `users`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | Default `gen_random_uuid()` |
| `email` | `VARCHAR(255)` | `UNIQUE, NOT NULL` | Login identifier |
| `password_hash` | `VARCHAR(255)` | `NOT NULL` | Argon2 / bcrypt hash |
| `full_name` | `VARCHAR(150)` | `NOT NULL` | Display name |
| `phone` | `VARCHAR(30)` | `NOT NULL` | E.164 format |
| `role` | `ENUM` | `NOT NULL` | `patient`, `hospital`, `driver`, `admin` |
| `hospital_id` | `UUID` | `FK -> hospitals.id, NULL` | Required when `role = 'hospital'` |
| `is_active` | `BOOLEAN` | `DEFAULT true` | Account status |
| `created_at` | `TIMESTAMPTZ` | `DEFAULT now()` | |

### `patients`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | |
| `user_id` | `UUID` | `FK -> users.id, UNIQUE, NOT NULL` | Owner account |
| `date_of_birth` | `DATE` | `NULL` | |
| `blood_group` | `VARCHAR(10)` | `NULL` | e.g., `O+`, `AB-` |
| `allergies` | `TEXT` | `NULL` | Critical triage info |
| `medical_conditions` | `TEXT` | `NULL` | Chronic conditions / medications |
| `home_address` | `TEXT` | `NULL` | Fallback address text |
| `home_location` | `GEOGRAPHY(Point, 4326)` | `NULL` | Priority-3 location fallback |
| `created_at` | `TIMESTAMPTZ` | `DEFAULT now()` | |

### `emergency_contacts`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | |
| `patient_id` | `UUID` | `FK -> patients.id, NOT NULL` | |
| `name` | `VARCHAR(150)` | `NOT NULL` | |
| `relationship` | `VARCHAR(60)` | `NOT NULL` | e.g., `Spouse`, `Parent` |
| `phone` | `VARCHAR(30)` | `NOT NULL` | |
| `telegram_chat_id` | `VARCHAR(64)` | `NULL` | Used for Telegram Bot API alerts |
| `priority_order` | `INTEGER` | `DEFAULT 1` | Notification order |

### `devices`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | |
| `device_uid` | `VARCHAR(64)` | `UNIQUE, NOT NULL` | Hardware/simulator ID (e.g., `WB-ESP32-001`) |
| `api_key_hash` | `VARCHAR(255)` | `NOT NULL` | SHA-256 / Argon2 hash of `X-Device-Key` |
| `patient_id` | `UUID` | `FK -> patients.id, NULL` | Bound patient |
| `firmware_version` | `VARCHAR(32)` | `DEFAULT 'sim-0.1'` | |
| `battery_pct` | `INTEGER` | `NULL` | Last reported battery |
| `last_seen_at` | `TIMESTAMPTZ` | `NULL` | Watchdog staleness check |
| `is_active` | `BOOLEAN` | `DEFAULT true` | |

### `device_telemetry`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `BIGSERIAL` | `PK` | High-volume time-series |
| `device_id` | `UUID` | `FK -> devices.id, NOT NULL` | |
| `recorded_at` | `TIMESTAMPTZ` | `NOT NULL` | Device timestamp |
| `received_at` | `TIMESTAMPTZ` | `DEFAULT now()` | Server receipt timestamp |
| `accel_magnitude_g` | `DOUBLE PRECISION` | `NULL` | MPU6050 resultant acceleration |
| `is_immobile` | `BOOLEAN` | `NULL` | Post-impact immobility flag |
| `heart_rate_bpm` | `INTEGER` | `NULL` | MAX30102 (`NULL` or simulated) |
| `spo2_pct` | `DOUBLE PRECISION` | `NULL` | MAX30102 (`NULL` or simulated) |
| `vitals_is_simulated` | `BOOLEAN` | `NOT NULL, DEFAULT true` | Explicit flag distinguishing simulated vs real |
| `location` | `GEOGRAPHY(Point, 4326)` | `NULL` | Wristband GPS fix |
| `battery_pct` | `INTEGER` | `NULL` | |

### `patient_locations`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `BIGSERIAL` | `PK` | |
| `patient_id` | `UUID` | `FK -> patients.id, NOT NULL` | |
| `location` | `GEOGRAPHY(Point, 4326)` | `NOT NULL` | Priority-2 location from Patient PWA |
| `accuracy_m` | `DOUBLE PRECISION` | `NULL` | Browser Geolocation accuracy |
| `recorded_at` | `TIMESTAMPTZ` | `DEFAULT now()` | |

### `hospitals`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | |
| `name` | `VARCHAR(200)` | `NOT NULL` | |
| `address` | `TEXT` | `NOT NULL` | |
| `phone` | `VARCHAR(30)` | `NOT NULL` | |
| `location` | `GEOGRAPHY(Point, 4326)` | `NOT NULL` | PostGIS spatial index |
| `is_accepting_cases` | `BOOLEAN` | `DEFAULT true` | Capacity toggle |
| `available_er_beds` | `INTEGER` | `DEFAULT 5` | |
| `is_simulated` | `BOOLEAN` | `NOT NULL, DEFAULT true` | Explicit dev simulation flag |

### `ambulances`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | |
| `hospital_id` | `UUID` | `FK -> hospitals.id, NULL` | Home base hospital |
| `driver_user_id` | `UUID` | `FK -> users.id, UNIQUE, NULL` | Assigned driver |
| `vehicle_number` | `VARCHAR(40)` | `UNIQUE, NOT NULL` | e.g., `AMB-SIM-101` |
| `status` | `ENUM` | `NOT NULL` | `AVAILABLE`, `DISPATCHED`, `EN_ROUTE`, `ARRIVED`, `AT_HOSPITAL`, `OFFLINE` |
| `current_location` | `GEOGRAPHY(Point, 4326)` | `NULL` | Updated live by Driver PWA |
| `last_location_at` | `TIMESTAMPTZ` | `NULL` | |
| `is_simulated` | `BOOLEAN` | `NOT NULL, DEFAULT true` | Explicit dev simulation flag |

### `cases`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | |
| `case_code` | `VARCHAR(24)` | `UNIQUE, NOT NULL` | Human-readable e.g. `CSP-2026-0001` |
| `source_event_id` | `VARCHAR(128)` | `UNIQUE, NOT NULL` | **Deduplication key** from wristband or SOS |
| `patient_id` | `UUID` | `FK -> patients.id, NOT NULL` | |
| `device_id` | `UUID` | `FK -> devices.id, NULL` | Null if manual PWA SOS |
| `trigger_type` | `ENUM` | `NOT NULL` | `WRISTBAND_IMPACT`, `MANUAL_SOS` |
| `status` | `ENUM` | `NOT NULL` | `ALERT_RECEIVED`, `HOSPITAL_NOTIFIED`, `HOSPITAL_ACCEPTED`, `AMBULANCE_ASSIGNED`, `EN_ROUTE`, `ARRIVED`, `AT_HOSPITAL`, `CLOSED`, `FALSE_ALARM` |
| `incident_location` | `GEOGRAPHY(Point, 4326)` | `NOT NULL` | Resolved via 3-tier priority |
| `location_source` | `ENUM` | `NOT NULL` | `WRISTBAND_GPS`, `PWA_LAST_KNOWN`, `HOME_ADDRESS` |
| `hospital_id` | `UUID` | `FK -> hospitals.id, NULL` | Currently notified / accepted hospital |
| `ambulance_id` | `UUID` | `FK -> ambulances.id, NULL` | Assigned ambulance |
| `hospital_notified_at` | `TIMESTAMPTZ` | `NULL` | Used by 60s escalation watchdog |
| `escalation_count` | `INTEGER` | `DEFAULT 0` | Number of hospital escalations |
| `rejected_hospital_ids` | `JSONB` | `DEFAULT '[]'` | Prevents re-notifying declined/timed-out hospitals |
| `estimated_arrival_at` | `TIMESTAMPTZ` | `NULL` | From OSRM |
| `notes` | `TEXT` | `NULL` | Triage / clinical summary |
| `created_at` | `TIMESTAMPTZ` | `DEFAULT now()` | |
| `closed_at` | `TIMESTAMPTZ` | `NULL` | |

### `case_events`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `BIGSERIAL` | `PK` | Immutable audit log |
| `case_id` | `UUID` | `FK -> cases.id, NOT NULL` | |
| `from_status` | `VARCHAR(32)` | `NULL` | |
| `to_status` | `VARCHAR(32)` | `NOT NULL` | |
| `actor_type` | `ENUM` | `NOT NULL` | `DEVICE`, `PATIENT`, `HOSPITAL`, `DRIVER`, `DISPATCH_ENGINE`, `SYSTEM_WATCHDOG`, `ADMIN` |
| `actor_id` | `UUID` | `NULL` | User or device ID |
| `message` | `TEXT` | `NULL` | Human-readable transition reason |
| `metadata` | `JSONB` | `DEFAULT '{}'` | e.g., OSRM ETA, hospital ID, vitals snapshot |
| `created_at` | `TIMESTAMPTZ` | `DEFAULT now()` | |

### `case_expenses`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | |
| `case_id` | `UUID` | `FK -> cases.id, NOT NULL` | |
| `recorded_by_user_id` | `UUID` | `FK -> users.id, NOT NULL` | Hospital staff |
| `category` | `ENUM` | `NOT NULL` | `AMBULANCE`, `EMERGENCY_TRIAGE`, `MEDICATION`, `DIAGNOSTICS`, `OTHER` |
| `description` | `VARCHAR(255)` | `NOT NULL` | |
| `amount_cents` | `INTEGER` | `NOT NULL, CHECK >= 0` | Integer minor units to avoid float rounding |
| `currency` | `CHAR(3)` | `DEFAULT 'INR'` | |
| `created_at` | `TIMESTAMPTZ` | `DEFAULT now()` | |

## 3.3 Required Indexes

- **Spatial GIST Indexes**: `hospitals(location)`, `ambulances(current_location)`, `cases(incident_location)`, `patients(home_location)`.
- **Deduplication Unique Index**: `cases(source_event_id)`.
- **Watchdog Lookup Index**: `cases(status, hospital_notified_at)` where `status = 'HOSPITAL_NOTIFIED'`.
- **Time-Series Index**: `device_telemetry(device_id, recorded_at DESC)` and `patient_locations(patient_id, recorded_at DESC)`.
