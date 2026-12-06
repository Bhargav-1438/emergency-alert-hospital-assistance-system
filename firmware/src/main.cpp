// CSP Emergency Alert & Hospital Assistance System — ESP32 Firmware
// Converted from CSP_pre_separation.h: BLE replaced with Wi-Fi + HTTPS.
//
// PROTOTYPE SECURITY NOTE:
// Uses WiFiClientSecure::setInsecure() for prototype compatibility, which skips
// TLS certificate verification and is vulnerable to MITM attacks.
// Production firmware MUST pin the backend/CA root certificate with setCACert().

#include <Arduino.h>
#include <ArduinoJson.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <Wire.h>
#include <math.h>
#include <time.h>

#if __has_include("secrets.h")
#include "secrets.h"
#else
#pragma message("secrets.h not found; falling back to secrets.example.h placeholders")
#include "secrets.example.h"
#endif

namespace Config {
constexpr int SDA_PIN = 21;
constexpr int SCL_PIN = 22;
constexpr int BUZZER_PIN = 25;
constexpr int BUTTON_PIN = 33;

constexpr float IMPACT_G = 3.5f;
constexpr float STILL_G = 0.15f;
constexpr float STILL_GYRO = 0.35f;

constexpr uint32_t OBSERVE_MS = 4000;
constexpr uint32_t COUNTDOWN_MS = 15000;
constexpr uint32_t MOTION_STALE_MS = 100;
constexpr uint32_t BUTTON_DEBOUNCE_MS = 35;
constexpr uint32_t BUTTON_HOLD_MS = 1500;

constexpr uint32_t WIFI_RETRY_MS = 10000;
constexpr uint32_t TELEMETRY_PERIOD_MS = 10000;
constexpr uint32_t ACTIVE_CASE_POLL_MS = 5000;
constexpr uint32_t INITIAL_BACKOFF_MS = 2000;
constexpr uint32_t MAX_BACKOFF_MS = 30000;
constexpr uint32_t HTTP_TIMEOUT_MS = 8000;
}  // namespace Config

enum State : uint8_t {
  NORMAL_MONITORING,
  IMPACT_CANDIDATE,
  IMMOBILITY_CHECK,
  COUNTDOWN,
  PHYSIOLOGICAL_ASSESSMENT,
  EMERGENCY_ALERT,
  CANCELLED
};

static const char* kStateNames[] = {
    "NORMAL_MONITORING",
    "IMPACT_CANDIDATE",
    "IMMOBILITY_CHECK",
    "COUNTDOWN",
    "PHYSIOLOGICAL_ASSESSMENT",
    "EMERGENCY_ALERT",
    "CANCELLED",
};

enum Quality : uint8_t { UNAVAILABLE, NO_FINGER, ACQUIRING, POOR_SIGNAL, VALID };

struct Phys {
  float bpm = 0.0f;
  int spo2 = 0;
  bool bv = false;
  bool sv = false;
  Quality q = UNAVAILABLE;
};

struct PendingEvent {
  uint32_t seq;
  char eventId[64];
  char triggeredAt[32];
  float impactG;
  uint16_t immobilitySeconds;
  float bpm;
  uint8_t spo2;
  bool hasBpm;
  bool hasSpo2;
  bool vitalsSimulated;
  uint8_t mode;
};

Preferences prefs;
bool imuOK = false;
bool opticalOK = false;  // MAX30102 parked: physiology unavailable
bool motionValid = false;
bool saturated = false;
float accelG = 0.0f, gx = 0.0f, gy = 0.0f, gz = 0.0f;

uint32_t lastMotion = 0, stillSince = 0, lastMotionAttempt = 0;
bool batchStill = true;
bool impactPending = false, impactPendingSaturated = false;
float impactPeakG = 0.0f, eventPeakG = 0.0f;
bool impactSaturated = false;

uint16_t fifoHighWater = 0;
uint32_t fifoOverflowCount = 0, maxMotionGap = 0;
uint32_t maxReadUs = 0, maxTaskUs = 0;

State state = NORMAL_MONITORING;
uint32_t entered = 0;
uint8_t sim = 0;  // 0=REAL, 1=SIM:NORMAL, 2=SIM:HIGH, 3=SIM:LOW, 4=SIM:MISSING
bool inject = false, demoSequence = false;

PendingEvent pending{};
bool hasPending = false;
uint32_t nextRetryAt = 0;
uint32_t retryBackoffMs = Config::INITIAL_BACKOFF_MS;
uint32_t bootCount = 1;

uint32_t lastWifiAttempt = 0;
uint32_t lastTelemetryAt = 0;
uint32_t lastActiveCasePollAt = 0;
bool ntpConfigured = false;
String serialLine;

void transition(State s) {
  state = s;
  entered = millis();
  Serial.printf("State: %s\n", kStateNames[s]);
}

bool isSupportedMpuWhoAmI(uint8_t who) {
  return who == 0x68 || who == 0x70 || who == 0x71 || who == 0x74;
}

bool sensorRead(uint8_t address, uint8_t reg, uint8_t* dst, uint8_t size) {
  Wire.beginTransmission(address);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(address, size) != size) {
    while (Wire.available()) Wire.read();
    return false;
  }
  for (uint8_t i = 0; i < size; i++) {
    if (!Wire.available()) return false;
    int value = Wire.read();
    if (value < 0) return false;
    dst[i] = uint8_t(value);
  }
  return true;
}

bool sensorWrite(uint8_t address, uint8_t reg, uint8_t val) {
  Wire.beginTransmission(address);
  Wire.write(reg);
  Wire.write(val);
  return Wire.endTransmission() == 0;
}

void invalidateMotion() {
  motionValid = false;
  saturated = false;
  accelG = gx = gy = gz = 0.0f;
  batchStill = false;
}

bool mpuFifoReset() {
  if (!sensorWrite(0x68, 0x6A, 0x00)) return false;
  if (!sensorWrite(0x68, 0x6A, 0x04)) return false;
  uint32_t t0 = micros();
  uint8_t usr = 0x04;
  bool resetDone = false;
  while (micros() - t0 < 2000) {
    if (sensorRead(0x68, 0x6A, &usr, 1) && !(usr & 0x04)) {
      resetDone = true;
      break;
    }
    delayMicroseconds(20);
  }
  if (!resetDone) return false;
  if (!sensorWrite(0x68, 0x6A, 0x40)) return false;
  uint8_t cb[2] = {0xFF, 0xFF};
  if (!sensorRead(0x68, 0x72, cb, 2)) return false;
  uint16_t c = (uint16_t(cb[0]) << 8) | cb[1];
  return (c <= 24);
}

void formatIsoTimestamp(char* out, size_t outSize) {
  time_t nowSec = time(nullptr);
  if (nowSec > 1700000000) {
    struct tm tmUtc{};
    gmtime_r(&nowSec, &tmUtc);
    strftime(out, outSize, "%Y-%m-%dT%H:%M:%SZ", &tmUtc);
    return;
  }
  // Fallback when NTP has not synced yet: valid ISO-8601 UTC timestamp
  uint32_t sec = millis() / 1000;
  uint32_t hh = (sec / 3600) % 24;
  uint32_t mm = (sec / 60) % 60;
  uint32_t ss = sec % 60;
  snprintf(out, outSize, "2026-01-01T%02lu:%02lu:%02luZ",
           (unsigned long)hh, (unsigned long)mm, (unsigned long)ss);
}

Phys physiology() {
  // MAX30102 is parked in V1: real physiology is always unavailable.
  if (!sim) {
    return Phys{};
  }
  Phys p;
  p.q = (sim == 4) ? NO_FINGER : VALID;
  if (sim != 4) {
    p.bpm = (sim == 2) ? 135.0f : (sim == 3 ? 45.0f : 75.0f);
    p.spo2 = 98;
    p.bv = true;
    p.sv = true;
  }
  return p;
}

void clearPendingEvent() {
  hasPending = false;
  memset(&pending, 0, sizeof(pending));
  prefs.remove("pending");
  retryBackoffMs = Config::INITIAL_BACKOFF_MS;
  nextRetryAt = 0;
}

void makeEvent() {
  Phys p = physiology();
  uint32_t seq = prefs.getUInt("next", 1);
  prefs.putUInt("next", seq + 1);

  memset(&pending, 0, sizeof(pending));
  pending.seq = seq;
  snprintf(pending.eventId, sizeof(pending.eventId), "%s_b%lu_e%lu",
           DEVICE_UID, (unsigned long)bootCount, (unsigned long)seq);
  formatIsoTimestamp(pending.triggeredAt, sizeof(pending.triggeredAt));
  pending.impactG = (eventPeakG >= Config::IMPACT_G) ? eventPeakG : Config::IMPACT_G;
  pending.immobilitySeconds = static_cast<uint16_t>(Config::OBSERVE_MS / 1000);
  pending.hasBpm = p.bv;
  pending.bpm = p.bpm;
  pending.hasSpo2 = p.sv;
  pending.spo2 = static_cast<uint8_t>(p.spo2);
  pending.vitalsSimulated = (sim != 0);
  pending.mode = sim;

  hasPending = true;
  retryBackoffMs = Config::INITIAL_BACKOFF_MS;
  nextRetryAt = millis();  // Attempt immediate upload
  prefs.putBytes("pending", &pending, sizeof(pending));

  Serial.printf("Emergency %s (%s), retained in NVS until backend ACK\n",
                pending.eventId, sim ? "SIMULATION" : "REAL");
}

void healthTask(uint32_t now) {
  static uint32_t checked = 0;
  if (now - checked < 1000) return;
  checked = now;
  if (imuOK) {
    Wire.beginTransmission(0x68);
    if (Wire.endTransmission() != 0) {
      imuOK = false;
      invalidateMotion();
      Serial.println("IMU lost; detection disabled");
    }
  }
}

void freshnessTask(uint32_t now) {
  if (motionValid && now - lastMotion > Config::MOTION_STALE_MS) {
    invalidateMotion();
  }
}

void motionTask(uint32_t now) {
  if (!imuOK || now - lastMotionAttempt < 10) return;
  lastMotionAttempt = now;
  uint32_t tTaskStart = micros();

  uint8_t countBytes[2];
  if (!sensorRead(0x68, 0x72, countBytes, 2)) {
    invalidateMotion();
    Serial.println("IMU FIFO count read failed");
    return;
  }
  uint16_t count = (uint16_t(countBytes[0]) << 8) | countBytes[1];
  if (count > fifoHighWater) fifoHighWater = count;
  if (count >= 512) {
    fifoOverflowCount++;
    Serial.printf("MPU FIFO overflow (%u bytes); resetting\n", count);
    if (!mpuFifoReset()) {
      imuOK = false;
      Serial.println("MPU FIFO reset failed; IMU disabled");
    }
    invalidateMotion();
    return;
  }

  static uint8_t misalignedCount = 0;
  if (count % 12 != 0) {
    if (++misalignedCount >= 5) {
      Serial.printf("MPU FIFO persistent byte misalignment (%u bytes); resetting\n", count);
      if (!mpuFifoReset()) {
        imuOK = false;
        Serial.println("MPU FIFO reset failed; IMU disabled");
      }
      invalidateMotion();
      misalignedCount = 0;
      return;
    }
  } else {
    misalignedCount = 0;
  }

  uint8_t availableFrames = count / 12;
  if (availableFrames == 0) {
    if (motionValid && millis() - lastMotion > Config::MOTION_STALE_MS) {
      invalidateMotion();
    }
    return;
  }

  uint8_t framesToRead = availableFrames > 6 ? 6 : availableFrames;
  uint8_t bytesToRead = framesToRead * 12;
  uint8_t buf[72];
  uint32_t tReadStart = micros();
  if (!sensorRead(0x68, 0x74, buf, bytesToRead)) {
    Serial.println("IMU FIFO data read failed; resetting FIFO");
    if (!mpuFifoReset()) {
      imuOK = false;
      Serial.println("MPU FIFO reset failed; IMU disabled");
    }
    invalidateMotion();
    return;
  }
  uint32_t readUs = micros() - tReadStart;
  if (readUs > maxReadUs) maxReadUs = readUs;
  if (lastMotion > 0) {
    uint32_t gap = now - lastMotion;
    if (gap > maxMotionGap) maxMotionGap = gap;
  }

  auto toI16 = [&](int i) -> int16_t {
    return int16_t((uint16_t(buf[i]) << 8) | buf[i + 1]);
  };
  constexpr float gyroScale = 0.0174532925199433f / 65.5f;
  bool currentBatchStill = true;

  for (uint8_t f = 0; f < framesToRead; f++) {
    int off = f * 12;
    float fx = toI16(off + 0) / 2048.0f;
    float fy = toI16(off + 2) / 2048.0f;
    float fz = toI16(off + 4) / 2048.0f;
    float fgx = toI16(off + 6) * gyroScale;
    float fgy = toI16(off + 8) * gyroScale;
    float fgz = toI16(off + 10) * gyroScale;

    float fg = sqrtf(fx * fx + fy * fy + fz * fz);
    bool fsat = fabsf(fx) > 15.5f || fabsf(fy) > 15.5f || fabsf(fz) > 15.5f;
    float fgyroMag = sqrtf(fgx * fgx + fgy * fgy + fgz * fgz);
    bool frameStill = (!fsat) && (fabsf(fg - 1.0f) < Config::STILL_G) && (fgyroMag < Config::STILL_GYRO);
    if (!frameStill) currentBatchStill = false;

    if (state == NORMAL_MONITORING && (fg >= Config::IMPACT_G || fsat)) {
      impactPending = true;
      if (fsat) impactPendingSaturated = true;
      if (fg > impactPeakG) impactPeakG = fg;
    } else if (state == IMPACT_CANDIDATE && fg > eventPeakG) {
      eventPeakG = fg;
      if (fsat) impactSaturated = true;
    }

    if (f == framesToRead - 1) {
      accelG = fg;
      gx = fgx;
      gy = fgy;
      gz = fgz;
      saturated = fsat;
    }
  }

  uint8_t postBytes[2];
  if (!sensorRead(0x68, 0x72, postBytes, 2)) {
    invalidateMotion();
    Serial.println("IMU post-read FIFO count failed");
    return;
  }
  uint16_t postCount = (uint16_t(postBytes[0]) << 8) | postBytes[1];
  if (postCount >= 512) {
    fifoOverflowCount++;
    Serial.printf("MPU post-read FIFO overflow (%u bytes); resetting\n", postCount);
    if (!mpuFifoReset()) {
      imuOK = false;
      Serial.println("MPU FIFO reset failed after post-read overflow; IMU disabled");
    }
    invalidateMotion();
    return;
  }

  batchStill = (postCount >= 12) ? false : currentBatchStill;
  lastMotion = millis();
  motionValid = true;

  uint32_t taskUs = micros() - tTaskStart;
  if (taskUs > maxTaskUs) maxTaskUs = taskUs;
}

void accidentTask(uint32_t now) {
  bool demoStill = demoSequence && sim;
  bool still = demoStill || (motionValid && (now - lastMotion < Config::MOTION_STALE_MS) && batchStill);

  switch (state) {
    case NORMAL_MONITORING:
      if (!hasPending && (inject || impactPending || (motionValid && (accelG >= Config::IMPACT_G || saturated)))) {
        eventPeakG = impactPending ? impactPeakG : (inject ? 4.9f : accelG);
        impactSaturated = saturated || impactPendingSaturated;
        impactPending = false;
        impactPendingSaturated = false;
        impactPeakG = 0.0f;
        inject = false;
        stillSince = 0;
        transition(IMPACT_CANDIDATE);
      }
      break;
    case IMPACT_CANDIDATE:
      if (now - entered >= 250) {
        stillSince = 0;
        transition(IMMOBILITY_CHECK);
      }
      break;
    case IMMOBILITY_CHECK:
      if (still) {
        if (!stillSince) stillSince = now;
        if (now - stillSince >= Config::OBSERVE_MS) transition(COUNTDOWN);
      } else {
        stillSince = 0;
      }
      if (state == IMMOBILITY_CHECK && now - entered > 8000) {
        demoSequence = false;
        eventPeakG = 0.0f;
        transition(NORMAL_MONITORING);
      }
      break;
    case COUNTDOWN:
      if (now - entered >= Config::COUNTDOWN_MS) transition(PHYSIOLOGICAL_ASSESSMENT);
      break;
    case PHYSIOLOGICAL_ASSESSMENT:
      if (now - entered >= 2000) {
        transition(EMERGENCY_ALERT);
        makeEvent();
      }
      break;
    case CANCELLED:
      if (now - entered >= 3000) {
        demoSequence = false;
        eventPeakG = 0.0f;
        transition(NORMAL_MONITORING);
      }
      break;
    case EMERGENCY_ALERT:
      break;
  }

  now = millis();
  bool buzz = (state == COUNTDOWN && (now - entered) % 1000 < 200) ||
              (state == EMERGENCY_ALERT && (now - entered) % 1500 < 400);
  digitalWrite(Config::BUZZER_PIN, buzz ? HIGH : LOW);
}

void cancel() {
  if (state != NORMAL_MONITORING && state != CANCELLED) {
    // Silencing/cancelling locally does NOT clear an already-persisted pending event.
    digitalWrite(Config::BUZZER_PIN, LOW);
    inject = false;
    demoSequence = false;
    impactPending = false;
    impactPendingSaturated = false;
    impactPeakG = 0.0f;
    eventPeakG = 0.0f;
    transition(CANCELLED);
  }
}

void buttonTask(uint32_t now) {
  static bool raw = HIGH;
  static bool stable = HIGH;
  static uint32_t changedAt = 0;
  static uint32_t pressedAt = 0;
  static bool holdTriggered = false;

  bool r = digitalRead(Config::BUTTON_PIN);
  if (r != raw) {
    raw = r;
    changedAt = now;
  }
  if (r != stable && now - changedAt >= Config::BUTTON_DEBOUNCE_MS) {
    stable = r;
    if (stable == LOW) {
      pressedAt = now;
      holdTriggered = false;
    } else {
      holdTriggered = false;
    }
  }
  if (stable == LOW && !holdTriggered && (now - pressedAt >= Config::BUTTON_HOLD_MS)) {
    holdTriggered = true;
    Serial.println("Button hold (1.5s) detected -> CANCEL");
    cancel();
  }
}

void wifiTask(uint32_t now) {
  if (WiFi.status() == WL_CONNECTED) {
    if (!ntpConfigured) {
      configTime(0, 0, "pool.ntp.org", "time.nist.gov");
      ntpConfigured = true;
    }
    return;
  }
  if (now - lastWifiAttempt >= Config::WIFI_RETRY_MS) {
    lastWifiAttempt = now;
    Serial.printf("Connecting Wi-Fi SSID=%s...\n", WIFI_SSID);
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  }
}

bool postDeviceAlert() {
  if (WiFi.status() != WL_CONNECTED) return false;

  WiFiClientSecure client;
  // PROTOTYPE ONLY: skips TLS certificate verification. Pin CA cert in production.
  client.setInsecure();

  HTTPClient http;
  String url = String(BACKEND_BASE_URL) + "/api/v1/alerts/device";
  if (!http.begin(client, url)) {
    Serial.println("HTTPS begin() failed for /api/v1/alerts/device");
    return false;
  }
  http.setTimeout(Config::HTTP_TIMEOUT_MS);
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-Device-Key", DEVICE_API_KEY);

  JsonDocument doc;
  doc["event_id"] = pending.eventId;
  doc["device_uid"] = DEVICE_UID;
  doc["triggered_at"] = pending.triggeredAt;
  doc["impact_g"] = pending.impactG;
  doc["immobility_seconds"] = pending.immobilitySeconds;
  if (pending.hasBpm) {
    doc["heart_rate_bpm"] = static_cast<int>(lroundf(pending.bpm));
  } else {
    doc["heart_rate_bpm"] = nullptr;
  }
  if (pending.hasSpo2) {
    doc["spo2_pct"] = static_cast<float>(pending.spo2);
  } else {
    doc["spo2_pct"] = nullptr;
  }
  doc["vitals_is_simulated"] = pending.vitalsSimulated;
  doc["gps_lat"] = nullptr;
  doc["gps_lng"] = nullptr;

  String body;
  serializeJson(doc, body);

  int code = http.POST(body);
  String respBody = http.getString();
  http.end();

  if (code == 200 || code == 201) {
    JsonDocument respDoc;
    DeserializationError err = deserializeJson(respDoc, respBody);
    const char* ackStatus = (!err && respDoc["ack_status"].is<const char*>())
                                ? respDoc["ack_status"].as<const char*>()
                                : "";
    if (strcmp(ackStatus, "ACKNOWLEDGED") == 0) {
      const char* caseCode = respDoc["case_code"] | "UNKNOWN";
      const char* caseStatus = respDoc["case_status"] | "UNKNOWN";
      Serial.printf("Backend ACK received (%d): case=%s status=%s\n", code, caseCode, caseStatus);
      clearPendingEvent();
      return true;
    }
    Serial.printf("Unexpected 2xx response without ACKNOWLEDGED: %s\n", respBody.c_str());
    return false;
  }

  if (code >= 400 && code < 500) {
    // Fail fast on 4xx client/auth/validation errors
    Serial.printf("Non-retryable HTTP %d on /alerts/device; dropping pending event: %s\n",
                  code, respBody.c_str());
    clearPendingEvent();
    return false;
  }

  // Network error (code <= 0) or 5xx: retain in NVS and retry with exponential backoff
  Serial.printf("Alert upload failed (HTTP %d); retaining in NVS, retrying in %lu ms\n",
                code, (unsigned long)retryBackoffMs);
  nextRetryAt = millis() + retryBackoffMs;
  retryBackoffMs = min(retryBackoffMs * 2, Config::MAX_BACKOFF_MS);
  return false;
}

void sendTelemetry(uint32_t now) {
  if (WiFi.status() != WL_CONNECTED) return;

  WiFiClientSecure client;
  // PROTOTYPE ONLY: skips TLS certificate verification. Pin CA cert in production.
  client.setInsecure();

  HTTPClient http;
  String url = String(BACKEND_BASE_URL) + "/api/v1/devices/" + String(DEVICE_UID) + "/telemetry";
  if (!http.begin(client, url)) return;

  http.setTimeout(Config::HTTP_TIMEOUT_MS);
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-Device-Key", DEVICE_API_KEY);

  Phys p = physiology();
  char recordedAt[32];
  formatIsoTimestamp(recordedAt, sizeof(recordedAt));

  JsonDocument doc;
  doc["recorded_at"] = recordedAt;
  if (motionValid) {
    doc["accel_magnitude_g"] = accelG;
    doc["is_immobile"] = batchStill;
  } else if (sim) {
    doc["accel_magnitude_g"] = 1.00f;
    doc["is_immobile"] = (state == IMMOBILITY_CHECK || state == COUNTDOWN);
  } else {
    doc["accel_magnitude_g"] = nullptr;
    doc["is_immobile"] = false;
  }
  if (p.bv) {
    doc["heart_rate_bpm"] = static_cast<int>(lroundf(p.bpm));
  } else {
    doc["heart_rate_bpm"] = nullptr;
  }
  if (p.sv) {
    doc["spo2_pct"] = static_cast<float>(p.spo2);
  } else {
    doc["spo2_pct"] = nullptr;
  }
  doc["vitals_is_simulated"] = (sim != 0);
  doc["gps_lat"] = nullptr;
  doc["gps_lng"] = nullptr;
  doc["battery_pct"] = nullptr;

  String body;
  serializeJson(doc, body);
  int code = http.POST(body);
  http.end();

  lastTelemetryAt = now;
  Serial.printf("Telemetry POST -> HTTP %d (%s)\n", code, sim ? "SIMULATION" : "REAL");
}

void pollActiveCase(uint32_t now) {
  if (WiFi.status() != WL_CONNECTED) return;

  WiFiClientSecure client;
  // PROTOTYPE ONLY: skips TLS certificate verification. Pin CA cert in production.
  client.setInsecure();

  HTTPClient http;
  String url = String(BACKEND_BASE_URL) + "/api/v1/devices/" + String(DEVICE_UID) + "/active-case";
  if (!http.begin(client, url)) return;

  http.setTimeout(Config::HTTP_TIMEOUT_MS);
  http.addHeader("X-Device-Key", DEVICE_API_KEY);

  int code = http.GET();
  String respBody = http.getString();
  http.end();
  lastActiveCasePollAt = now;

  if (code == 200) {
    JsonDocument doc;
    if (!deserializeJson(doc, respBody)) {
      bool hasActive = doc["has_active_case"] | false;
      const char* caseStatus = doc["status"] | "";
      const char* caseCode = doc["case_code"] | "";
      if (!hasActive || strcmp(caseStatus, "FALSE_ALARM") == 0 || strcmp(caseStatus, "CLOSED") == 0) {
        if (state == EMERGENCY_ALERT && !hasPending) {
          Serial.printf("Case %s ended (%s); silencing alarm\n", caseCode, caseStatus);
          transition(CANCELLED);
        }
      } else {
        Serial.printf("Active case %s: %s\n", caseCode, caseStatus);
      }
    }
  }
}

void networkTask(uint32_t now) {
  wifiTask(now);
  if (WiFi.status() != WL_CONNECTED) return;

  if (hasPending && int32_t(now - nextRetryAt) >= 0) {
    postDeviceAlert();
    return;
  }

  if (state == EMERGENCY_ALERT && !hasPending && now - lastActiveCasePollAt >= Config::ACTIVE_CASE_POLL_MS) {
    pollActiveCase(now);
    return;
  }

  if (now - lastTelemetryAt >= Config::TELEMETRY_PERIOD_MS) {
    sendTelemetry(now);
  }
}

void command(const char* c) {
  Serial.printf("Control: %s\n", c);
  if (!strcmp(c, "ACK") || !strncmp(c, "ACK:", 4)) {
    if (!hasPending) {
      Serial.println("No pending event to ACK");
      return;
    }
    if (!strcmp(c, "ACK") || !strcmp(c + 4, pending.eventId) ||
        strtoul(c + 4, nullptr, 10) == pending.seq) {
      clearPendingEvent();
      demoSequence = false;
      eventPeakG = 0.0f;
      if (state == EMERGENCY_ALERT) transition(CANCELLED);
      Serial.println("Pending event manually acknowledged");
    }
    return;
  }

  if (!strcmp(c, "CANCEL")) {
    cancel();
    return;
  }

  if (!strcmp(c, "IMPACT")) {
    if (sim && state == NORMAL_MONITORING && !hasPending) {
      inject = true;
      demoSequence = true;
    } else {
      Serial.println("IMPACT requires SIM:* mode in NORMAL_MONITORING with no pending event");
    }
    return;
  }

  if (state != NORMAL_MONITORING || hasPending) {
    Serial.println("Mode change locked during event");
    return;
  }

  const char* modes[] = {"REAL", "SIM:NORMAL", "SIM:HIGH", "SIM:LOW", "SIM:MISSING"};
  for (int i = 0; i < 5; i++) {
    if (!strcmp(c, modes[i])) {
      sim = static_cast<uint8_t>(i);
      demoSequence = false;
      inject = false;
      impactPending = false;
      impactPendingSaturated = false;
      impactPeakG = 0.0f;
      eventPeakG = 0.0f;
      Serial.println(sim ? "SIMULATION" : "REAL");
      return;
    }
  }
  Serial.println("Unknown command");
}

void initMpu() {
  uint8_t who = 0;
  if (!sensorRead(0x68, 0x75, &who, 1)) {
    Serial.println("MPU INIT: I2C read failed at WHO_AM_I (0x75)");
  } else if (!isSupportedMpuWhoAmI(who)) {
    Serial.printf("MPU INIT: Unexpected WHO_AM_I 0x%02X (expected 0x68/0x70/0x71/0x74)\n", who);
  } else {
    Serial.printf("MPU INIT: Detected chip ID 0x%02X (MPU-compatible)\n", who);
    if (!sensorWrite(0x68, 0x6B, 0x80)) {
      Serial.println("MPU INIT: Write failed during device reset (0x6B=0x80)");
    } else {
      delay(50);
      uint32_t resetStart = millis();
      uint8_t pwr = 0x80;
      bool resetOk = false;
      while (millis() - resetStart < 150) {
        if (sensorRead(0x68, 0x6B, &pwr, 1) && !(pwr & 0x80)) {
          resetOk = true;
          break;
        }
        delay(5);
      }
      if (!resetOk) {
        Serial.printf("MPU INIT: Device reset timeout, PWR_MGMT_1=0x%02X\n", pwr);
      } else {
        delay(10);
        if (!sensorWrite(0x68, 0x6B, 0x01)) {
          Serial.println("MPU INIT: Write failed waking device (0x6B=0x01)");
        } else {
          delay(10);
          bool cfgOk = sensorWrite(0x68, 0x19, 4) &&
                       sensorWrite(0x68, 0x1A, 0x03) &&
                       sensorWrite(0x68, 0x1B, 0x08) &&
                       sensorWrite(0x68, 0x1C, 0x18) &&
                       sensorWrite(0x68, 0x1D, 0x02) &&
                       sensorWrite(0x68, 0x23, 0x78) &&
                       sensorWrite(0x68, 0x38, 0x01) &&
                       mpuFifoReset();
          if (cfgOk) {
            imuOK = true;
            Serial.println("MPU INIT: Config verified");
          } else {
            Serial.println("MPU INIT: Configuration or FIFO reset failed");
          }
        }
      }
    }
  }
  Serial.println(imuOK ? "MPU6050 OK" : "MPU6050 FAILED: detection unavailable");
}

void setup() {
  Serial.begin(115200);
  pinMode(Config::BUZZER_PIN, OUTPUT);
  digitalWrite(Config::BUZZER_PIN, LOW);
  pinMode(Config::BUTTON_PIN, INPUT_PULLUP);

  Wire.begin(Config::SDA_PIN, Config::SCL_PIN);
  Wire.setTimeOut(20);
  Wire.setClock(100000);

  initMpu();

  prefs.begin("csp-v1", false);
  bootCount = prefs.getUInt("boot", 0) + 1;
  prefs.putUInt("boot", bootCount);

  if (prefs.getBytesLength("pending") == sizeof(PendingEvent)) {
    prefs.getBytes("pending", &pending, sizeof(PendingEvent));
    hasPending = true;
    sim = pending.mode ? 1 : 0;
    nextRetryAt = millis();
    transition(EMERGENCY_ALERT);
    Serial.printf("Restored pending event %s from NVS\n", pending.eventId);
  }

  WiFi.mode(WIFI_STA);
  wifiTask(millis());

  opticalOK = false;  // MAX30102 parked for V1: zero optical bus traffic
  Serial.println("MAX30102 PARKED: physiology unavailable (detection-only mode)");
  Serial.println("CSP V1 Wi-Fi/HTTPS ready; commands: REAL, SIM:NORMAL, SIM:HIGH, SIM:LOW, SIM:MISSING, IMPACT, CANCEL, ACK");
}

void loop() {
  uint32_t now = millis();
  healthTask(now);
  motionTask(millis());
  buttonTask(millis());

  while (Serial.available()) {
    char ch = static_cast<char>(Serial.read());
    if (ch == '\n') {
      serialLine.trim();
      if (serialLine.length() > 0) {
        command(serialLine.c_str());
      }
      serialLine = "";
    } else if (ch != '\r') {
      if (serialLine.length() < 48) {
        serialLine += ch;
      } else {
        serialLine = "";
      }
    }
  }

  freshnessTask(millis());
  accidentTask(millis());
  networkTask(millis());
  yield();
}
