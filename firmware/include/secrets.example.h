#pragma once

// Copy this file to firmware/include/secrets.h and fill in real values.
// NEVER commit firmware/include/secrets.h.

#define WIFI_SSID "YOUR_WIFI_SSID"
#define WIFI_PASSWORD "YOUR_WIFI_PASSWORD"

// Base URL without trailing slash (e.g., https://csp-emergency-backend.onrender.com)
#define BACKEND_BASE_URL "https://csp-emergency-backend.onrender.com"

// Unique device identifier registered in /api/v1/devices/register (separate from sim devices)
#define DEVICE_UID "WB-ESP32-001"

// One-time X-Device-Key returned by POST /api/v1/devices/register
#define DEVICE_API_KEY "REPLACE_WITH_DEVICE_API_KEY"
