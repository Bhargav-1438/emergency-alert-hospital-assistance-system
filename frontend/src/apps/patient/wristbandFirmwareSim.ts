export type SimMode = "SIM:NORMAL" | "SIM:HIGH" | "SIM:LOW" | "SIM:MISSING";

export type FirmwareState =
  | "NORMAL_MONITORING"
  | "IMPACT_CANDIDATE"
  | "IMMOBILITY_CHECK"
  | "COUNTDOWN"
  | "EMERGENCY_ALERT"
  | "CANCELLED";

export type ScenarioKind = "FALL" | "STUMBLE";

export const FIRMWARE_CONSTANTS = {
  IMPACT_THRESHOLD_G: 3.5,
  IMMOBILITY_OBSERVE_MS: 4000,
  COUNTDOWN_MS: 15000,
  HOLD_CANCEL_MS: 1500,
  IMPACT_CANDIDATE_MS: 250,
  CANCELLED_RESET_MS: 3000,
  STUMBLE_MOVEMENT_AT_MS: 4000,
  STUMBLE_MOVEMENT_HOLD_MS: 1000,
} as const;

export const MODE_VITALS: Record<
  SimMode,
  { label: string; bpm: number | null; spo2: number | null; statusText: string }
> = {
  "SIM:NORMAL": {
    label: "Normal — 75 bpm, 98% SpO2",
    bpm: 75,
    spo2: 98,
    statusText: "SIMULATED",
  },
  "SIM:HIGH": {
    label: "High HR — 135 bpm, 98% SpO2",
    bpm: 135,
    spo2: 98,
    statusText: "SIMULATED",
  },
  "SIM:LOW": {
    label: "Low HR — 45 bpm, 98% SpO2",
    bpm: 45,
    spo2: 98,
    statusText: "SIMULATED",
  },
  "SIM:MISSING": {
    label: "Unavailable — sensor parked",
    bpm: null,
    spo2: null,
    statusText: "UNAVAILABLE (MAX30102 PARKED)",
  },
};

export interface AccelSample {
  t: number;
  g: number;
}

export interface SerialLogEntry {
  id: number;
  ts: string;
  text: string;
}

export function formatSerialTime(date: Date = new Date()): string {
  const hh = String(date.getHours()).padStart(2, "0");
  const mm = String(date.getMinutes()).padStart(2, "0");
  const ss = String(date.getSeconds()).padStart(2, "0");
  const ms = String(date.getMilliseconds()).padStart(3, "0");
  return `${hh}:${mm}:${ss}.${ms}`;
}

export function isBuzzerActive(state: FirmwareState, stateEnteredAtMs: number, nowMs: number): boolean {
  const elapsed = Math.max(0, nowMs - stateEnteredAtMs);
  if (state === "COUNTDOWN") {
    return elapsed % 1000 < 200;
  }
  if (state === "EMERGENCY_ALERT") {
    return elapsed % 1500 < 400;
  }
  return false;
}

export function computeSimulatedAccel(
  state: FirmwareState,
  scenario: ScenarioKind | null,
  stateElapsedMs: number,
): number {
  const jitter = (Math.sin(Date.now() / 180) + Math.cos(Date.now() / 310)) * 0.025;
  switch (state) {
    case "IMPACT_CANDIDATE":
      return scenario === "STUMBLE" ? 4.25 : 4.9;
    case "IMMOBILITY_CHECK":
      if (scenario === "STUMBLE" && stateElapsedMs >= FIRMWARE_CONSTANTS.STUMBLE_MOVEMENT_AT_MS) {
        return 1.85;
      }
      return 1.0 + jitter * 0.3;
    case "COUNTDOWN":
    case "EMERGENCY_ALERT":
      return 1.0 + jitter * 0.25;
    case "CANCELLED":
    case "NORMAL_MONITORING":
    default:
      return 1.0 + jitter;
  }
}
