import { useEffect, useRef, useState } from "react";
import { Activity, AlertTriangle, CheckCircle2, HeartPulse, Radio, RotateCcw, ShieldCheck } from "lucide-react";
import { ApiError } from "../../shared/api/client";
import { simulateDeviceAlert, simulateDeviceTelemetry } from "../../shared/api/patients";
import { SimulatedBadge } from "../../shared/design/SimulatedBadge";
import type { AlertAckResponse, DeviceSummaryResponse } from "../../shared/types/api";

type SimMode = "SIM:NORMAL" | "SIM:HIGH" | "SIM:LOW" | "SIM:MISSING";

type SimState =
  | "NORMAL_MONITORING"
  | "IMPACT_CANDIDATE"
  | "IMMOBILITY_CHECK"
  | "COUNTDOWN"
  | "EMERGENCY_ALERT"
  | "CANCELLED";

type AckState = "IDLE" | "PENDING_ACK" | "ACKNOWLEDGED" | "FAILED";

const MODE_VITALS: Record<SimMode, { label: string; bpm: number | null; spo2: number | null }> = {
  "SIM:NORMAL": { label: "Normal (75 bpm, 98%)", bpm: 75, spo2: 98 },
  "SIM:HIGH": { label: "High HR (135 bpm, 98%)", bpm: 135, spo2: 98 },
  "SIM:LOW": { label: "Low HR (45 bpm, 98%)", bpm: 45, spo2: 98 },
  "SIM:MISSING": { label: "Missing / Parked (Unavailable)", bpm: null, spo2: null },
};

const IMMOBILITY_DURATION_MS = 4000;
const COUNTDOWN_DURATION_MS = 15000;
const HOLD_CANCEL_MS = 1500;

interface Props {
  devices: DeviceSummaryResponse[];
  hasActiveCase: boolean;
  currentCoords: { lat: number; lng: number } | null;
  onAlertAcknowledged: () => Promise<void>;
}

export function WristbandSimulatorCard({
  devices,
  hasActiveCase,
  currentCoords,
  onAlertAcknowledged,
}: Props) {
  const [selectedUid, setSelectedUid] = useState<string>("");
  const [mode, setMode] = useState<SimMode>("SIM:NORMAL");
  const [simState, setSimState] = useState<SimState>("NORMAL_MONITORING");
  const [accelG, setAccelG] = useState<number>(1.0);
  const [immobilityElapsedMs, setImmobilityElapsedMs] = useState<number>(0);
  const [countdownRemainingMs, setCountdownRemainingMs] = useState<number>(COUNTDOWN_DURATION_MS);

  const [holdProgressPct, setHoldProgressPct] = useState<number>(0);
  const [ackState, setAckState] = useState<AckState>("IDLE");
  const [ackResponse, setAckResponse] = useState<AlertAckResponse | null>(null);
  const [ackError, setAckError] = useState<string | null>(null);
  const [pendingEventId, setPendingEventId] = useState<string | null>(null);

  const holdIntervalRef = useRef<number | null>(null);
  const holdStartRef = useRef<number>(0);
  const stateTimerRef = useRef<number | null>(null);
  const phaseIntervalRef = useRef<number | null>(null);

  useEffect(() => {
    if (!selectedUid && devices.length > 0) {
      const active = devices.find((d) => d.is_active) ?? devices[0];
      setSelectedUid(active.device_uid);
    }
  }, [devices, selectedUid]);

  useEffect(() => {
    return () => {
      if (stateTimerRef.current) window.clearTimeout(stateTimerRef.current);
      if (phaseIntervalRef.current) window.clearInterval(phaseIntervalRef.current);
      if (holdIntervalRef.current) window.clearInterval(holdIntervalRef.current);
    };
  }, []);

  const clearTimers = () => {
    if (stateTimerRef.current) {
      window.clearTimeout(stateTimerRef.current);
      stateTimerRef.current = null;
    }
    if (phaseIntervalRef.current) {
      window.clearInterval(phaseIntervalRef.current);
      phaseIntervalRef.current = null;
    }
  };

  const stopHold = () => {
    if (holdIntervalRef.current) {
      window.clearInterval(holdIntervalRef.current);
      holdIntervalRef.current = null;
    }
    setHoldProgressPct(0);
  };

  const submitAlertToBackend = async (eventId: string, uid: string, simMode: SimMode) => {
    setAckState("PENDING_ACK");
    setAckError(null);
    const vitals = MODE_VITALS[simMode];
    try {
      const ack = await simulateDeviceAlert(uid, {
        event_id: eventId,
        triggered_at: new Date().toISOString(),
        impact_g: 4.9,
        immobility_seconds: 4,
        heart_rate_bpm: vitals.bpm,
        spo2_pct: vitals.spo2,
        gps_lat: currentCoords?.lat ?? null,
        gps_lng: currentCoords?.lng ?? null,
      });
      setAckResponse(ack);
      setAckState(ack.ack_status === "ACKNOWLEDGED" ? "ACKNOWLEDGED" : "FAILED");
      await onAlertAcknowledged();
    } catch (err) {
      setAckState("FAILED");
      setAckError(err instanceof ApiError ? err.message : "Failed to reach backend alert endpoint.");
    }
  };

  const handleTriggerImpact = () => {
    if (!selectedUid || simState !== "NORMAL_MONITORING" || hasActiveCase) return;
    clearTimers();
    setAckState("IDLE");
    setAckResponse(null);
    setAckError(null);
    setPendingEventId(null);

    setSimState("IMPACT_CANDIDATE");
    setAccelG(4.9);

    // Record simulated telemetry snapshot (non-blocking)
    const vitals = MODE_VITALS[mode];
    void simulateDeviceTelemetry(selectedUid, {
      recorded_at: new Date().toISOString(),
      accel_magnitude_g: 4.9,
      is_immobile: false,
      heart_rate_bpm: vitals.bpm,
      spo2_pct: vitals.spo2,
      vitals_is_simulated: true,
      gps_lat: currentCoords?.lat ?? null,
      gps_lng: currentCoords?.lng ?? null,
      battery_pct: 88,
    }).catch(() => undefined);

    stateTimerRef.current = window.setTimeout(() => {
      setSimState("IMMOBILITY_CHECK");
      setAccelG(1.0);
      setImmobilityElapsedMs(0);
      const immStart = Date.now();

      phaseIntervalRef.current = window.setInterval(() => {
        const elapsed = Date.now() - immStart;
        setImmobilityElapsedMs(Math.min(elapsed, IMMOBILITY_DURATION_MS));
        if (elapsed >= IMMOBILITY_DURATION_MS) {
          if (phaseIntervalRef.current) {
            window.clearInterval(phaseIntervalRef.current);
            phaseIntervalRef.current = null;
          }
          setSimState("COUNTDOWN");
          setCountdownRemainingMs(COUNTDOWN_DURATION_MS);
          const cdStart = Date.now();

          phaseIntervalRef.current = window.setInterval(() => {
            const cdElapsed = Date.now() - cdStart;
            const rem = Math.max(0, COUNTDOWN_DURATION_MS - cdElapsed);
            setCountdownRemainingMs(rem);
            if (rem === 0) {
              if (phaseIntervalRef.current) {
                window.clearInterval(phaseIntervalRef.current);
                phaseIntervalRef.current = null;
              }
              const uidPart =
                typeof crypto !== "undefined" && "randomUUID" in crypto
                  ? crypto.randomUUID().slice(0, 10)
                  : `${Date.now()}`;
              const evtId = `sim_${selectedUid}_${uidPart}`;
              setPendingEventId(evtId);
              setSimState("EMERGENCY_ALERT");
              void submitAlertToBackend(evtId, selectedUid, mode);
            }
          }, 100);
        }
      }, 100);
    }, 250);
  };

  const executeCancel = () => {
    clearTimers();
    stopHold();
    setSimState("CANCELLED");
    setAccelG(1.0);
    stateTimerRef.current = window.setTimeout(() => {
      setSimState("NORMAL_MONITORING");
    }, 2500);
  };

  const startHold = () => {
    if (simState !== "IMMOBILITY_CHECK" && simState !== "COUNTDOWN") return;
    stopHold();
    holdStartRef.current = Date.now();
    holdIntervalRef.current = window.setInterval(() => {
      const elapsed = Date.now() - holdStartRef.current;
      const pct = Math.min(100, (elapsed / HOLD_CANCEL_MS) * 100);
      setHoldProgressPct(pct);
      if (elapsed >= HOLD_CANCEL_MS) {
        executeCancel();
      }
    }, 40);
  };

  const handleReset = () => {
    clearTimers();
    stopHold();
    setSimState("NORMAL_MONITORING");
    setAccelG(1.0);
    setImmobilityElapsedMs(0);
    setCountdownRemainingMs(COUNTDOWN_DURATION_MS);
    setAckState("IDLE");
    setAckResponse(null);
    setAckError(null);
    setPendingEventId(null);
  };

  const vitals = MODE_VITALS[mode];
  const canChangeMode = simState === "NORMAL_MONITORING";
  const isCancellable = simState === "IMMOBILITY_CHECK" || simState === "COUNTDOWN";

  return (
    <div className="rounded-card border border-slate-200 bg-white p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Radio className="h-4 w-4 text-[#0F4C81]" />
          <h3 className="font-display text-sm font-bold text-slate-900">
            Wristband Impact &amp; Fall Simulator
          </h3>
        </div>
        <SimulatedBadge label="SIMULATED WRISTBAND" />
      </div>

      <p className="text-[11px] text-slate-500">
        Simulated sensor values &amp; events (3.5g impact, 4s immobility, 15s countdown, 1.5s hold-to-cancel).
        Uses authenticated backend mediation without exposing device keys in browser code.
      </p>

      {devices.length === 0 ? (
        <div className="rounded-md border border-dashed border-slate-300 bg-slate-50 p-3 text-xs text-slate-600">
          Bind a wristband in Profile first to run the live backend-integrated wristband simulation.
        </div>
      ) : (
        <>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <div>
              <label className="block text-[11px] font-medium text-slate-600">
                Target Device
              </label>
              <select
                value={selectedUid}
                disabled={!canChangeMode}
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
                Simulated Vitals Mode
              </label>
              <select
                value={mode}
                disabled={!canChangeMode}
                onChange={(e) => setMode(e.target.value as SimMode)}
                className="mt-1 w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-800 disabled:opacity-60"
              >
                {(Object.keys(MODE_VITALS) as SimMode[]).map((m) => (
                  <option key={m} value={m}>
                    {m} — {MODE_VITALS[m].label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Sensor Status Readout */}
          <div className="grid grid-cols-3 gap-2 rounded-md bg-slate-50 p-2.5 text-xs">
            <div>
              <span className="block text-[10px] uppercase tracking-wide text-slate-500">
                State
              </span>
              <span className="font-mono font-semibold text-slate-900">{simState}</span>
            </div>
            <div>
              <span className="flex items-center gap-1 text-[10px] uppercase tracking-wide text-slate-500">
                <Activity className="h-3 w-3" /> Accel (Sim)
              </span>
              <span className="font-mono font-semibold text-slate-900">{accelG.toFixed(2)}g</span>
            </div>
            <div>
              <span className="flex items-center gap-1 text-[10px] uppercase tracking-wide text-slate-500">
                <HeartPulse className="h-3 w-3" /> Vitals (Sim)
              </span>
              <span className="font-mono font-semibold text-slate-900">
                {vitals.bpm !== null ? `${vitals.bpm} bpm / ${vitals.spo2}%` : "Unavailable"}
              </span>
            </div>
          </div>

          {/* Immobility Observation Progress */}
          {simState === "IMMOBILITY_CHECK" && (
            <div className="rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
              <div className="flex justify-between font-medium">
                <span>Immobility Observation (4.0s required)</span>
                <span className="font-mono">{(immobilityElapsedMs / 1000).toFixed(1)}s / 4.0s</span>
              </div>
              <div className="mt-1.5 h-2 w-full overflow-hidden rounded-full bg-amber-200">
                <div
                  className="h-full bg-amber-600 transition-all"
                  style={{ width: `${(immobilityElapsedMs / IMMOBILITY_DURATION_MS) * 100}%` }}
                />
              </div>
            </div>
          )}

          {/* 15s Countdown Display */}
          {simState === "COUNTDOWN" && (
            <div className="rounded-md border border-red-200 bg-red-50 p-3 text-xs text-red-900">
              <div className="flex items-center justify-between font-semibold">
                <span className="flex items-center gap-1.5">
                  <AlertTriangle className="h-4 w-4 text-[#DC2626]" />
                  Emergency Countdown Active
                </span>
                <span className="font-mono text-base font-bold text-[#DC2626]">
                  {Math.ceil(countdownRemainingMs / 1000)}s
                </span>
              </div>
              <div className="mt-1.5 h-2 w-full overflow-hidden rounded-full bg-red-200">
                <div
                  className="h-full bg-[#DC2626] transition-all"
                  style={{ width: `${(countdownRemainingMs / COUNTDOWN_DURATION_MS) * 100}%` }}
                />
              </div>
            </div>
          )}

          {/* Hold-to-Cancel Button (1.5s continuous hold) */}
          {isCancellable && (
            <button
              type="button"
              onPointerDown={startHold}
              onPointerUp={stopHold}
              onPointerLeave={stopHold}
              onPointerCancel={stopHold}
              className="relative w-full overflow-hidden rounded-md border-2 border-[#0F4C81] bg-white px-4 py-2.5 text-xs font-bold text-[#0F4C81] select-none"
            >
              <span
                className="absolute inset-y-0 left-0 bg-[#0F4C81]/15 transition-none"
                style={{ width: `${holdProgressPct}%` }}
              />
              <span className="relative">
                Hold 1.5s to Cancel ({Math.round(holdProgressPct)}%)
              </span>
            </button>
          )}

          {simState === "CANCELLED" && (
            <div className="rounded-md border border-slate-200 bg-slate-100 px-3 py-2 text-xs font-medium text-slate-700">
              Alert cancelled locally during hold. Returning to NORMAL_MONITORING...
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
                <div className="flex items-center gap-1.5 text-[#059669] font-medium">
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
                      onClick={() => void submitAlertToBackend(pendingEventId, selectedUid, mode)}
                      className="ml-2 underline font-semibold"
                    >
                      Retry Upload
                    </button>
                  )}
                </div>
              )}
            </div>
          )}

          {/* Trigger / Reset Controls */}
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={!canChangeMode || hasActiveCase || !selectedUid}
              onClick={handleTriggerImpact}
              className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-md bg-[#0F4C81] px-3 py-2 text-xs font-semibold text-white hover:bg-[#0c3d68] disabled:opacity-50"
            >
              <CheckCircle2 className="h-3.5 w-3.5" />
              {hasActiveCase ? "Active Case Open" : "Trigger Simulated Impact (4.9g)"}
            </button>
            {simState !== "NORMAL_MONITORING" && (
              <button
                type="button"
                onClick={handleReset}
                className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Reset
              </button>
            )}
          </div>
        </>
      )}
    </div>
  );
}
