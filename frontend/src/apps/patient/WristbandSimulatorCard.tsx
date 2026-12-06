import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Bell,
  Footprints,
  HeartPulse,
  Radio,
  RotateCcw,
  ShieldCheck,
  Terminal,
} from "lucide-react";
import { ApiError } from "../../shared/api/client";
import { simulateDeviceAlert, simulateDeviceTelemetry } from "../../shared/api/patients";
import { SimulatedBadge } from "../../shared/design/SimulatedBadge";
import type { AlertAckResponse, DeviceSummaryResponse } from "../../shared/types/api";
import {
  type AccelSample,
  computeSimulatedAccel,
  FIRMWARE_CONSTANTS,
  type FirmwareState,
  formatSerialTime,
  isBuzzerActive,
  MODE_VITALS,
  type ScenarioKind,
  type SerialLogEntry,
  type SimMode,
} from "./wristbandFirmwareSim";

type AckState = "IDLE" | "PENDING_ACK" | "ACKNOWLEDGED" | "FAILED";

const MAX_GRAPH_SAMPLES = 45;
const SAMPLE_INTERVAL_MS = 120;
const GRAPH_WIDTH = 360;
const GRAPH_HEIGHT = 110;
const GRAPH_MAX_G = 6.0;

interface Props {
  devices: DeviceSummaryResponse[];
  hasActiveCase: boolean;
  currentCoords: { lat: number; lng: number } | null;
  onAlertAcknowledged: () => Promise<void>;
}

function mapGToY(g: number): number {
  const clamped = Math.max(0, Math.min(GRAPH_MAX_G, g));
  return GRAPH_HEIGHT - 10 - (clamped / GRAPH_MAX_G) * (GRAPH_HEIGHT - 20);
}

export function WristbandSimulatorCard({
  devices,
  hasActiveCase,
  currentCoords,
  onAlertAcknowledged,
}: Props) {
  const [selectedUid, setSelectedUid] = useState<string>("");
  const [mode, setMode] = useState<SimMode>("SIM:NORMAL");
  const [simState, setSimState] = useState<FirmwareState>("NORMAL_MONITORING");

  const [accelG, setAccelG] = useState<number>(1.0);
  const [accelHistory, setAccelHistory] = useState<AccelSample[]>(() =>
    Array.from({ length: MAX_GRAPH_SAMPLES }, (_, idx) => ({ t: idx, g: 1.0 })),
  );
  const [buzzerOn, setBuzzerOn] = useState<boolean>(false);

  const [immobilityElapsedMs, setImmobilityElapsedMs] = useState<number>(0);
  const [countdownRemainingMs, setCountdownRemainingMs] = useState<number>(
    FIRMWARE_CONSTANTS.COUNTDOWN_MS,
  );
  const [alertElapsedSec, setAlertElapsedSec] = useState<number>(0);
  const [holdProgressPct, setHoldProgressPct] = useState<number>(0);

  const [ackState, setAckState] = useState<AckState>("IDLE");
  const [ackResponse, setAckResponse] = useState<AlertAckResponse | null>(null);
  const [ackError, setAckError] = useState<string | null>(null);
  const [pendingEventId, setPendingEventId] = useState<string | null>(null);

  const [serialLogs, setSerialLogs] = useState<SerialLogEntry[]>(() => [
    { id: 1, ts: formatSerialTime(), text: "ESP32 Virtual Lab boot (115200 baud)" },
    {
      id: 2,
      ts: formatSerialTime(),
      text: "Firmware logic simulator — TypeScript port, not running on physical hardware.",
    },
    {
      id: 3,
      ts: formatSerialTime(),
      text: "MAX30102 PARKED: physiology unavailable (simulated/unavailable mode only)",
    },
    { id: 4, ts: formatSerialTime(), text: "State: NORMAL_MONITORING (threshold=3.50g)" },
  ]);

  const logSeqRef = useRef<number>(5);
  const serialEndRef = useRef<HTMLDivElement | null>(null);

  const stateRef = useRef<FirmwareState>("NORMAL_MONITORING");
  const scenarioRef = useRef<ScenarioKind | null>(null);
  const stateEnteredAtRef = useRef<number>(Date.now());
  const sampleCounterRef = useRef<number>(MAX_GRAPH_SAMPLES);

  const stateTimerRef = useRef<number | null>(null);
  const phaseIntervalRef = useRef<number | null>(null);
  const holdIntervalRef = useRef<number | null>(null);
  const holdActiveRef = useRef<boolean>(false);
  const holdStartRef = useRef<number>(0);
  const alertDispatchedEventIdRef = useRef<string | null>(null);

  const appendLog = useCallback((text: string) => {
    const entry: SerialLogEntry = {
      id: logSeqRef.current++,
      ts: formatSerialTime(),
      text,
    };
    setSerialLogs((prev) => [...prev.slice(-49), entry]);
  }, []);

  const transitionState = useCallback(
    (next: FirmwareState, note?: string) => {
      stateRef.current = next;
      stateEnteredAtRef.current = Date.now();
      setSimState(next);
      appendLog(note ? `State: ${next} (${note})` : `State: ${next}`);
    },
    [appendLog],
  );

  useEffect(() => {
    if (!selectedUid && devices.length > 0) {
      const active = devices.find((d) => d.is_active) ?? devices[0];
      setSelectedUid(active.device_uid);
    }
  }, [devices, selectedUid]);

  useEffect(() => {
    serialEndRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [serialLogs]);

  // Continuous 120ms sensor & buzzer sampling loop
  useEffect(() => {
    const id = window.setInterval(() => {
      const now = Date.now();
      const currentState = stateRef.current;
      const elapsed = now - stateEnteredAtRef.current;
      const g = computeSimulatedAccel(currentState, scenarioRef.current, elapsed);
      setAccelG(g);
      setAccelHistory((prev) => [
        ...prev.slice(-(MAX_GRAPH_SAMPLES - 1)),
        { t: sampleCounterRef.current++, g },
      ]);
      setBuzzerOn(isBuzzerActive(currentState, stateEnteredAtRef.current, now));
      if (currentState === "EMERGENCY_ALERT") {
        setAlertElapsedSec(Math.floor(elapsed / 1000));
      }
    }, SAMPLE_INTERVAL_MS);
    return () => window.clearInterval(id);
  }, []);

  const clearPhaseTimers = useCallback(() => {
    if (stateTimerRef.current !== null) {
      window.clearTimeout(stateTimerRef.current);
      stateTimerRef.current = null;
    }
    if (phaseIntervalRef.current !== null) {
      window.clearInterval(phaseIntervalRef.current);
      phaseIntervalRef.current = null;
    }
  }, []);

  const stopHold = useCallback(() => {
    holdActiveRef.current = false;
    if (holdIntervalRef.current !== null) {
      window.clearInterval(holdIntervalRef.current);
      holdIntervalRef.current = null;
    }
    setHoldProgressPct(0);
  }, []);

  useEffect(() => {
    return () => {
      clearPhaseTimers();
      stopHold();
    };
  }, [clearPhaseTimers, stopHold]);

  const submitAlertToBackend = useCallback(
    async (eventId: string, uid: string, simMode: SimMode, impactG: number) => {
      setAckState("PENDING_ACK");
      setAckError(null);
      const vitals = MODE_VITALS[simMode];
      appendLog(`HTTPS POST /devices/${uid}/simulate-alert event_id=${eventId}`);
      try {
        const ack = await simulateDeviceAlert(uid, {
          event_id: eventId,
          triggered_at: new Date().toISOString(),
          impact_g: impactG,
          immobility_seconds: FIRMWARE_CONSTANTS.IMMOBILITY_OBSERVE_MS / 1000,
          heart_rate_bpm: vitals.bpm,
          spo2_pct: vitals.spo2,
          gps_lat: currentCoords?.lat ?? null,
          gps_lng: currentCoords?.lng ?? null,
        });
        setAckResponse(ack);
        setAckState(ack.ack_status === "ACKNOWLEDGED" ? "ACKNOWLEDGED" : "FAILED");
        appendLog(
          `Backend ${ack.ack_status}: case=${ack.case_code} status=${ack.case_status}${
            ack.deduplicated ? " (deduplicated)" : ""
          }`,
        );
        await onAlertAcknowledged();
      } catch (err) {
        const msg = err instanceof ApiError ? err.message : "Failed to reach backend alert endpoint.";
        setAckState("FAILED");
        setAckError(msg);
        appendLog(`Backend error: ${msg}`);
      }
    },
    [appendLog, currentCoords, onAlertAcknowledged],
  );

  const handleTriggerScenario = (scenario: ScenarioKind) => {
    if (!selectedUid || stateRef.current !== "NORMAL_MONITORING" || hasActiveCase) return;
    clearPhaseTimers();
    stopHold();
    setAckState("IDLE");
    setAckResponse(null);
    setAckError(null);
    setPendingEventId(null);
    alertDispatchedEventIdRef.current = null;

    scenarioRef.current = scenario;

    const peakG = scenario === "STUMBLE" ? 4.25 : 4.9;
    transitionState("IMPACT_CANDIDATE", `scenario=${scenario}, peak=${peakG.toFixed(2)}g >= 3.50g`);

    const vitals = MODE_VITALS[mode];
    void simulateDeviceTelemetry(selectedUid, {
      recorded_at: new Date().toISOString(),
      accel_magnitude_g: peakG,
      is_immobile: false,
      heart_rate_bpm: vitals.bpm,
      spo2_pct: vitals.spo2,
      vitals_is_simulated: true,
      gps_lat: currentCoords?.lat ?? null,
      gps_lng: currentCoords?.lng ?? null,
      battery_pct: 88,
    }).catch(() => undefined);

    stateTimerRef.current = window.setTimeout(() => {
      transitionState("IMMOBILITY_CHECK", "observing 4.0s stillness");
      setImmobilityElapsedMs(0);
      const immStart = Date.now();
      let stumbleLogged = false;

      phaseIntervalRef.current = window.setInterval(() => {
        const elapsed = Date.now() - immStart;
        setImmobilityElapsedMs(Math.min(elapsed, FIRMWARE_CONSTANTS.IMMOBILITY_OBSERVE_MS));

        if (
          scenario === "STUMBLE" &&
          !stumbleLogged &&
          elapsed >= FIRMWARE_CONSTANTS.STUMBLE_MOVEMENT_AT_MS
        ) {
          stumbleLogged = true;
          clearPhaseTimers();
          appendLog("IMMOBILITY WINDOW COMPLETE");
          appendLog("MOVEMENT DETECTED (1.85G)");
          appendLog("FALSE ALARM PREVENTED");
          stateTimerRef.current = window.setTimeout(() => {
            scenarioRef.current = null;
            transitionState("NORMAL_MONITORING", "recovered from stumble");
          }, FIRMWARE_CONSTANTS.STUMBLE_MOVEMENT_HOLD_MS);
          return;
        }

        if (scenario === "FALL" && elapsed >= FIRMWARE_CONSTANTS.IMMOBILITY_OBSERVE_MS) {
          clearPhaseTimers();
          transitionState("COUNTDOWN", "immobility confirmed, 15s hold-to-cancel window");
          setCountdownRemainingMs(FIRMWARE_CONSTANTS.COUNTDOWN_MS);
          const cdStart = Date.now();

          phaseIntervalRef.current = window.setInterval(() => {
            const cdElapsed = Date.now() - cdStart;
            const rem = Math.max(0, FIRMWARE_CONSTANTS.COUNTDOWN_MS - cdElapsed);
            setCountdownRemainingMs(rem);
            if (rem === 0) {
              clearPhaseTimers();
              const uidPart =
                typeof crypto !== "undefined" && "randomUUID" in crypto
                  ? crypto.randomUUID().slice(0, 10)
                  : `${Date.now()}`;
              const evtId = `sim_${selectedUid}_${uidPart}`;
              if (alertDispatchedEventIdRef.current === evtId) return;
              alertDispatchedEventIdRef.current = evtId;
              setPendingEventId(evtId);
              transitionState("EMERGENCY_ALERT", `event_id=${evtId}`);
              void submitAlertToBackend(evtId, selectedUid, mode, peakG);
            }
          }, 100);
        }
      }, 100);
    }, FIRMWARE_CONSTANTS.IMPACT_CANDIDATE_MS);
  };

  const executeCancel = useCallback(() => {
    if (stateRef.current !== "IMMOBILITY_CHECK" && stateRef.current !== "COUNTDOWN") return;
    clearPhaseTimers();
    stopHold();
    scenarioRef.current = null;
    appendLog("GPIO33 1.5s hold completed -> CANCEL (no emergency alert sent)");
    transitionState("CANCELLED");

    stateTimerRef.current = window.setTimeout(() => {
      transitionState("NORMAL_MONITORING");
    }, FIRMWARE_CONSTANTS.CANCELLED_RESET_MS);
  }, [appendLog, clearPhaseTimers, stopHold, transitionState]);

  const startHold = useCallback(() => {
    if (
      holdActiveRef.current ||
      (stateRef.current !== "IMMOBILITY_CHECK" && stateRef.current !== "COUNTDOWN")
    ) {
      return;
    }
    holdActiveRef.current = true;
    holdStartRef.current = Date.now();
    holdIntervalRef.current = window.setInterval(() => {
      const elapsed = Date.now() - holdStartRef.current;
      const pct = Math.min(100, (elapsed / FIRMWARE_CONSTANTS.HOLD_CANCEL_MS) * 100);
      setHoldProgressPct(pct);
      if (elapsed >= FIRMWARE_CONSTANTS.HOLD_CANCEL_MS) {
        executeCancel();
      }
    }, 40);
  }, [executeCancel]);

  const handleHoldKeyDown = (e: React.KeyboardEvent<HTMLButtonElement>) => {
    if (e.key === " " || e.key === "Enter") {
      e.preventDefault();
      if (!e.repeat) {
        startHold();
      }
    }
  };

  const handleHoldKeyUp = (e: React.KeyboardEvent<HTMLButtonElement>) => {
    if (e.key === " " || e.key === "Enter") {
      e.preventDefault();
      stopHold();
    }
  };

  const handleReset = () => {
    clearPhaseTimers();
    stopHold();
    scenarioRef.current = null;
    alertDispatchedEventIdRef.current = null;
    setImmobilityElapsedMs(0);
    setCountdownRemainingMs(FIRMWARE_CONSTANTS.COUNTDOWN_MS);
    setAlertElapsedSec(0);
    setAckState("IDLE");
    setAckResponse(null);
    setAckError(null);
    setPendingEventId(null);
    transitionState("NORMAL_MONITORING", "manual lab reset");
  };

  const handleModeChange = (nextMode: SimMode) => {
    setMode(nextMode);
    appendLog(`Mode: ${nextMode} (${MODE_VITALS[nextMode].statusText})`);
  };

  const polylinePoints = useMemo(() => {
    const step = GRAPH_WIDTH / Math.max(1, accelHistory.length - 1);
    return accelHistory
      .map((sample, idx) => `${(idx * step).toFixed(1)},${mapGToY(sample.g).toFixed(1)}`)
      .join(" ");
  }, [accelHistory]);

  const thresholdY = mapGToY(FIRMWARE_CONSTANTS.IMPACT_THRESHOLD_G);
  const baselineY = mapGToY(1.0);

  const vitals = MODE_VITALS[mode];
  const canStartScenario = simState === "NORMAL_MONITORING" && !hasActiveCase && Boolean(selectedUid);
  const isCancellable = simState === "IMMOBILITY_CHECK" || simState === "COUNTDOWN";

  return (
    <div className="rounded-card border border-slate-200 bg-white p-4 space-y-3">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Radio className="h-4 w-4 text-[#0F4C81]" />
          <h3 className="font-display text-sm font-bold text-slate-900">
            Virtual Wristband Lab
          </h3>
        </div>
        <SimulatedBadge label="SIMULATED WRISTBAND" />
      </div>

      <p className="text-[11px] font-medium text-slate-600">
        Firmware logic simulator — TypeScript port, not running on physical hardware.
      </p>

      {devices.length === 0 ? (
        <div className="rounded-md border border-dashed border-slate-300 bg-slate-50 p-3 text-xs text-slate-600">
          Bind a wristband in Profile first to run the live backend-integrated Virtual Wristband Lab.
        </div>
      ) : (
        <>
          {/* Device & Vitals Mode Selectors */}
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <div>
              <label className="block text-[11px] font-medium text-slate-600">
                Target Device
              </label>
              <select
                value={selectedUid}
                disabled={simState !== "NORMAL_MONITORING"}
                onChange={(e) => setSelectedUid(e.target.value)}
                className="mt-1 w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-mono text-slate-800 disabled:opacity-60"
              >
                {devices.map((d) => (
                  <option key={d.id} value={d.device_uid}>
                    {d.device_uid}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-[11px] font-medium text-slate-600">
                Simulated vitals (heart-rate sensor inactive in current firmware)
              </label>
              <select
                value={mode}
                disabled={simState !== "NORMAL_MONITORING"}
                onChange={(e) => handleModeChange(e.target.value as SimMode)}
                className="mt-1 w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-800 disabled:opacity-60"
              >
                {(Object.keys(MODE_VITALS) as SimMode[]).map((m) => (
                  <option key={m} value={m}>
                    {MODE_VITALS[m].label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* OLED-Style Display + GPIO25 Buzzer Indicator */}
          <div className="rounded-md border border-slate-800 bg-slate-950 p-3 font-mono text-xs text-emerald-400">
            <div className="flex items-center justify-between border-b border-slate-800 pb-1.5 text-[10px] text-slate-400">
              <span>OLED // {selectedUid}</span>
              <span
                className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-semibold ${
                  buzzerOn
                    ? "bg-red-600 text-white"
                    : "bg-slate-800 text-slate-400"
                }`}
              >
                <Bell className="h-3 w-3" />
                GPIO25 BUZZER: {buzzerOn ? "ON" : "OFF"}
              </span>
            </div>

            <div className="mt-2 grid grid-cols-2 gap-2">
              <div>
                <span className="block text-[10px] text-slate-500">FIRMWARE STATE</span>
                <span className="font-bold text-emerald-300">{simState}</span>
              </div>
              <div className="text-right">
                <span className="block text-[10px] text-slate-500">PHASE TIMER</span>
                <span className="font-bold text-amber-300">
                  {simState === "COUNTDOWN"
                    ? `${Math.ceil(countdownRemainingMs / 1000)}s`
                    : simState === "EMERGENCY_ALERT"
                      ? `+${alertElapsedSec}s`
                      : simState === "IMMOBILITY_CHECK"
                        ? `${(immobilityElapsedMs / 1000).toFixed(1)}s / 4.0s`
                        : "--"}
                </span>
              </div>
            </div>

            <div className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-slate-800 pt-1.5 text-[11px]">
              <span className="inline-flex items-center gap-1 text-sky-300">
                <HeartPulse className="h-3.5 w-3.5" />
                {vitals.bpm !== null
                  ? `HR ${vitals.bpm} bpm | SpO2 ${vitals.spo2}% (SIMULATED)`
                  : "HR/SpO2: UNAVAILABLE (MAX30102 PARKED)"}
              </span>
              <span className="text-slate-400">ACCEL {accelG.toFixed(2)}g (SIM)</span>
            </div>
          </div>

          {/* Live Accelerometer Graph with 3.5G Threshold Line */}
          <div className="rounded-md border border-slate-200 bg-slate-50 p-2.5">
            <div className="mb-1 flex items-center justify-between text-[11px] text-slate-600">
              <span className="inline-flex items-center gap-1 font-medium">
                <Activity className="h-3.5 w-3.5 text-[#0F4C81]" />
                Simulated Accelerometer (|a| in g)
              </span>
              <span className="font-mono font-semibold text-slate-800">
                {accelG.toFixed(2)}g
              </span>
            </div>
            <svg
              viewBox={`0 0 ${GRAPH_WIDTH} ${GRAPH_HEIGHT}`}
              className="h-28 w-full overflow-visible rounded bg-white border border-slate-200"
              role="img"
              aria-label="Simulated accelerometer waveform with 3.5G impact threshold"
            >
              {/* 1.0G baseline */}
              <line
                x1={0}
                y1={baselineY}
                x2={GRAPH_WIDTH}
                y2={baselineY}
                stroke="#cbd5e1"
                strokeWidth="1"
                strokeDasharray="2 2"
              />
              <text x="4" y={baselineY - 3} fontSize="8" fill="#64748b">
                1.0G
              </text>

              {/* 3.5G threshold line */}
              <line
                x1={0}
                y1={thresholdY}
                x2={GRAPH_WIDTH}
                y2={thresholdY}
                stroke="#DC2626"
                strokeWidth="1.25"
                strokeDasharray="4 3"
              />
              <text x="4" y={thresholdY - 3} fontSize="8" fontWeight="bold" fill="#DC2626">
                3.5G IMPACT THRESHOLD
              </text>

              {/* Waveform */}
              <polyline
                fill="none"
                stroke="#0F4C81"
                strokeWidth="2"
                strokeLinejoin="round"
                points={polylinePoints}
              />
            </svg>
          </div>

          {/* Immobility / Countdown Progress */}
          {simState === "IMMOBILITY_CHECK" && (
            <div className="rounded-md border border-amber-200 bg-amber-50 p-2.5 text-xs text-amber-900">
              <div className="flex justify-between font-medium">
                <span>Immobility Observation (4.0s required)</span>
                <span className="font-mono">{(immobilityElapsedMs / 1000).toFixed(1)}s / 4.0s</span>
              </div>
              <div className="mt-1.5 h-2 w-full overflow-hidden rounded-full bg-amber-200">
                <div
                  className="h-full bg-amber-600 transition-all"
                  style={{
                    width: `${(immobilityElapsedMs / FIRMWARE_CONSTANTS.IMMOBILITY_OBSERVE_MS) * 100}%`,
                  }}
                />
              </div>
            </div>
          )}

          {simState === "COUNTDOWN" && (
            <div className="rounded-md border border-red-200 bg-red-50 p-2.5 text-xs text-red-900">
              <div className="flex items-center justify-between font-semibold">
                <span className="flex items-center gap-1.5">
                  <AlertTriangle className="h-4 w-4 text-[#DC2626]" />
                  Emergency Countdown Active (GPIO25 pulsing)
                </span>
                <span className="font-mono text-base font-bold text-[#DC2626]">
                  {Math.ceil(countdownRemainingMs / 1000)}s
                </span>
              </div>
              <div className="mt-1.5 h-2 w-full overflow-hidden rounded-full bg-red-200">
                <div
                  className="h-full bg-[#DC2626] transition-all"
                  style={{
                    width: `${(countdownRemainingMs / FIRMWARE_CONSTANTS.COUNTDOWN_MS) * 100}%`,
                  }}
                />
              </div>
            </div>
          )}

          {/* Hold-to-Cancel (Pointer + Keyboard) */}
          {isCancellable && (
            <button
              type="button"
              onPointerDown={startHold}
              onPointerUp={stopHold}
              onPointerLeave={stopHold}
              onPointerCancel={stopHold}
              onKeyDown={handleHoldKeyDown}
              onKeyUp={handleHoldKeyUp}
              onBlur={stopHold}
              className="relative w-full overflow-hidden rounded-md border-2 border-[#0F4C81] bg-white px-4 py-2.5 text-xs font-bold text-[#0F4C81] select-none focus:outline-none focus:ring-2 focus:ring-[#0F4C81]/40"
            >
              <span
                className="absolute inset-y-0 left-0 bg-[#0F4C81]/15 transition-none"
                style={{ width: `${holdProgressPct}%` }}
              />
              <span className="relative">
                Hold GPIO33 1.5s to Cancel (Space / Enter / Press) — {Math.round(holdProgressPct)}%
              </span>
            </button>
          )}

          {simState === "CANCELLED" && (
            <div className="rounded-md border border-slate-200 bg-slate-100 px-3 py-2 text-xs font-medium text-slate-700">
              Alert cancelled locally via 1.5s hold. Returning to NORMAL_MONITORING without creating a case...
            </div>
          )}

          {/* Emergency Alert & Backend ACK Status */}
          {simState === "EMERGENCY_ALERT" && (
            <div className="rounded-md border border-red-200 bg-red-50 p-3 text-xs space-y-1.5">
              <div className="flex items-center justify-between font-bold text-[#DC2626]">
                <span>EMERGENCY_ALERT</span>
                <span className="font-mono">{ackState}</span>
              </div>
              {pendingEventId && (
                <div className="font-mono text-[11px] text-slate-600">
                  event_id: {pendingEventId}
                </div>
              )}
              {ackResponse && (
                <div className="flex items-center gap-1.5 font-medium text-[#059669]">
                  <ShieldCheck className="h-4 w-4 shrink-0" />
                  <span>
                    Backend {ackResponse.ack_status}: {ackResponse.case_code} ({ackResponse.case_status})
                    {ackResponse.deduplicated ? " [deduplicated]" : ""}
                  </span>
                </div>
              )}
              {ackError && (
                <div className="text-[#DC2626]">
                  {ackError}
                  {pendingEventId && (
                    <button
                      type="button"
                      onClick={() =>
                        void submitAlertToBackend(pendingEventId, selectedUid, mode, 4.9)
                      }
                      className="ml-2 font-semibold underline"
                    >
                      Retry Upload
                    </button>
                  )}
                </div>
              )}
            </div>
          )}

          {/* Scenario Controls: Fall, Stumble, Reset */}
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={!canStartScenario}
              onClick={() => handleTriggerScenario("FALL")}
              className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-md bg-[#0F4C81] px-3 py-2 text-xs font-semibold text-white hover:bg-[#0c3d68] disabled:opacity-50"
            >
              <AlertTriangle className="h-3.5 w-3.5" />
              {hasActiveCase ? "Active Case Open" : "Fall (4.9g)"}
            </button>
            <button
              type="button"
              disabled={!canStartScenario}
              onClick={() => handleTriggerScenario("STUMBLE")}
              className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-md border border-[#0F4C81] bg-white px-3 py-2 text-xs font-semibold text-[#0F4C81] hover:bg-blue-50 disabled:opacity-50"
            >
              <Footprints className="h-3.5 w-3.5" />
              Stumble (4.25g)
            </button>
            <button
              type="button"
              onClick={handleReset}
              className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Reset
            </button>
          </div>

          {/* Serial Monitor Console */}
          <div className="rounded-md border border-slate-800 bg-slate-950 p-2.5 text-[11px] font-mono text-slate-200">
            <div className="mb-1 flex items-center gap-1.5 text-[10px] uppercase tracking-wider text-slate-400">
              <Terminal className="h-3 w-3" />
              Serial Monitor (115200)
            </div>
            <div className="max-h-32 space-y-0.5 overflow-y-auto">
              {serialLogs.map((entry) => (
                <div key={entry.id} className="leading-tight">
                  <span className="text-slate-500">[{entry.ts}]</span> {entry.text}
                </div>
              ))}
              <div ref={serialEndRef} />
            </div>
          </div>
        </>
      )}
    </div>
  );
}
