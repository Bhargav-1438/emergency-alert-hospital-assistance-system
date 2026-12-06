# ESP32 Firmware (`esp32dev`)

PlatformIO Arduino firmware for the CSP Emergency Alert & Hospital Assistance System wristband.

## Hardware & Pinout
- **I2C (`Wire`)**: `SDA = GPIO21`, `SCL = GPIO22`
- **IMU (MPU6050 / MPU-compatible)**: I2C `0x68`, accepts `WHO_AM_I` (`0x75`) values `0x68`, `0x70`, `0x71`, `0x74`
- **MAX30102**: Parked for V1 (zero optical bus traffic; HR/SpO2 unavailable in `REAL` mode)
- **Buzzer**: `GPIO25`
- **Cancel Button**: `GPIO33` (`INPUT_PULLUP`, requires a **1.5-second continuous hold**)

## Configuration
1. Copy `include/secrets.example.h` to `include/secrets.h` (git-ignored).
2. Set `WIFI_SSID`, `WIFI_PASSWORD`, `BACKEND_BASE_URL`, `DEVICE_UID`, and `DEVICE_API_KEY`.

> **Prototype Security Limitation:**  
> This firmware uses `WiFiClientSecure::setInsecure()`, which skips TLS certificate verification. Production deployments **must** pin the root CA certificate via `client.setCACert(...)`.

## Build
```bash
cd firmware
pio run -e esp32dev
```

## Serial Commands (`115200` baud)
- `REAL` — Real IMU detection mode (MAX30102 parked)
- `SIM:NORMAL` — Simulated vitals (75 bpm, 98% SpO2)
- `SIM:HIGH` — Simulated elevated HR (135 bpm, 98% SpO2)
- `SIM:LOW` — Simulated low HR (45 bpm, 98% SpO2)
- `SIM:MISSING` — Simulated missing vitals (`null`)
- `IMPACT` — Trigger simulated 3.5G+ impact in `SIM:*` mode
- `CANCEL` — Cancel active countdown/alert locally
- `ACK` — Manually acknowledge and clear the NVS-persisted pending event

## Backend Contract
- `POST /api/v1/alerts/device` (`X-Device-Key` header, NVS-persisted until `ack_status == "ACKNOWLEDGED"`, exponential backoff on network/5xx errors, fail-fast on 4xx)
- `POST /api/v1/devices/{device_uid}/telemetry` (`X-Device-Key` header)
- `GET /api/v1/devices/{device_uid}/active-case` (`X-Device-Key` header)
