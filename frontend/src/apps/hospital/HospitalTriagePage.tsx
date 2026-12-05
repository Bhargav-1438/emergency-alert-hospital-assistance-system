import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, CheckCircle2, Clock, HeartPulse, ShieldAlert, XCircle } from "lucide-react";
import { ApiError } from "../../shared/api/client";
import {
  acceptHospitalCase,
  declineHospitalCase,
  fetchHospitalAlerts,
} from "../../shared/api/hospitals";
import { AppShell } from "../../shared/design/AppShell";
import { SimulatedBadge } from "../../shared/design/SimulatedBadge";
import { StatusBadge } from "../../shared/design/StatusBadge";
import { EmergencyMap, type MapMarker } from "../../shared/maps/EmergencyMap";
import type { HospitalAlertSummary } from "../../shared/types/api";
import { useWebSocket } from "../../shared/ws/WebSocketProvider";

function secondsRemaining(notifiedAt: string | null, nowMs: number): number | null {
  if (!notifiedAt) return null;
  const deadline = new Date(notifiedAt).getTime() + 60_000;
  return Math.max(0, Math.ceil((deadline - nowMs) / 1000));
}

export function HospitalTriagePage() {
  const { subscribe } = useWebSocket();
  const [alerts, setAlerts] = useState<HospitalAlertSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionBusy, setActionBusy] = useState(false);
  const [dispatchWarning, setDispatchWarning] = useState<string | null>(null);
  const [declineReason, setDeclineReason] = useState("ER at full capacity");
  const [nowMs, setNowMs] = useState(() => Date.now());

  const loadAlerts = useCallback(async () => {
    try {
      const data = await fetchHospitalAlerts();
      setAlerts(data);
      setSelectedId((prev) =>
        prev && data.some((a) => a.case_id === prev) ? prev : (data[0]?.case_id ?? null),
      );
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load hospital alerts.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAlerts();
  }, [loadAlerts]);

  useEffect(() => {
    const timer = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    return subscribe((msg) => {
      if (
        msg.event === "ws.reconnected" ||
        msg.event === "hospital.alert_created" ||
        msg.event === "hospital.alert_escalated" ||
        msg.event === "case.status_changed"
      ) {
        loadAlerts();
      }
      if (msg.event === "dispatch.ambulance_unavailable") {
        setDispatchWarning(
          String(msg.data?.reason ?? "No available ambulance found in dispatch pool."),
        );
      }
    });
  }, [loadAlerts, subscribe]);

  const selected = useMemo(
    () => alerts.find((a) => a.case_id === selectedId) ?? alerts[0] ?? null,
    [alerts, selectedId],
  );

  const mapMarkers: MapMarker[] = useMemo(() => {
    if (!selected) return [];
    return [
      {
        id: selected.case_id,
        lat: selected.incident_lat,
        lng: selected.incident_lng,
        label: `${selected.case_code} — ${selected.patient.full_name}`,
        color: selected.status === "HOSPITAL_NOTIFIED" ? "red" : "amber",
      },
    ];
  }, [selected]);

  const handleAccept = async (caseId: string) => {
    setActionBusy(true);
    setDispatchWarning(null);
    setError(null);
    try {
      const res = await acceptHospitalCase(caseId);
      if (res.dispatch_warning) {
        setDispatchWarning(res.dispatch_warning);
      }
      await loadAlerts();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to accept case.");
    } finally {
      setActionBusy(false);
    }
  };

  const handleDecline = async (caseId: string) => {
    setActionBusy(true);
    setError(null);
    try {
      await declineHospitalCase(caseId, declineReason || "ER capacity unavailable");
      await loadAlerts();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to decline case.");
    } finally {
      setActionBusy(false);
    }
  };

  const remaining = selected ? secondsRemaining(selected.hospital_notified_at, nowMs) : null;

  return (
    <AppShell
      title="Hospital Emergency Triage"
      subtitle="Guntur Dispatch Network — Real-Time Case Queue"
      isSimulated={selected?.hospital_is_simulated ?? true}
    >
      {dispatchWarning && (
        <div className="mb-4 flex items-center gap-2 rounded-card border border-amber-300 bg-[#FEF3C7] px-4 py-3 text-sm font-medium text-[#D97706]">
          <AlertTriangle className="h-5 w-5 shrink-0" />
          <span>{dispatchWarning}</span>
        </div>
      )}

      {error && (
        <div className="mb-4 flex items-center gap-2 rounded-card border border-red-200 bg-[#FEE2E2] px-4 py-3 text-sm text-[#DC2626]">
          <ShieldAlert className="h-5 w-5 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {loading ? (
        <div className="rounded-card border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          Loading incoming emergency alerts...
        </div>
      ) : alerts.length === 0 ? (
        <div className="rounded-card border border-slate-200 bg-white p-10 text-center">
          <CheckCircle2 className="mx-auto h-10 w-10 text-[#059669]" />
          <h2 className="mt-3 font-display text-base font-bold text-slate-900">
            No Active Incoming Alerts
          </h2>
          <p className="mt-1 text-sm text-slate-500">
            Standby mode. New wristband impact or manual SOS alerts will appear here in real time.
          </p>
        </div>
      ) : (
        <div className="grid gap-5 lg:grid-cols-12">
          <div className="space-y-3 lg:col-span-5">
            <h2 className="font-display text-sm font-bold uppercase tracking-wider text-slate-500">
              Incoming &amp; Active Cases ({alerts.length})
            </h2>
            {alerts.map((alert) => {
              const isSelected = selected?.case_id === alert.case_id;
              const secs =
                alert.status === "HOSPITAL_NOTIFIED"
                  ? secondsRemaining(alert.hospital_notified_at, nowMs)
                  : null;
              return (
                <button
                  key={alert.case_id}
                  type="button"
                  onClick={() => setSelectedId(alert.case_id)}
                  className={`w-full rounded-card border p-4 text-left transition ${
                    isSelected
                      ? "border-[#0F4C81] bg-white ring-2 ring-[#0F4C81]/20"
                      : "border-slate-200 bg-white hover:border-slate-300"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-sm font-bold text-[#0F4C81]">
                      {alert.case_code}
                    </span>
                    <StatusBadge status={alert.status} />
                  </div>
                  <p className="mt-1.5 font-display text-base font-semibold text-slate-900">
                    {alert.patient.full_name}
                  </p>
                  <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-600">
                    <span>Blood: {alert.patient.blood_group ?? "Unknown"}</span>
                    <span>•</span>
                    <span className="font-mono">{alert.location_source}</span>
                  </div>

                  {secs !== null && (
                    <div className="mt-3">
                      <div className="flex items-center justify-between text-xs font-semibold text-[#D97706]">
                        <span className="inline-flex items-center gap-1">
                          <Clock className="h-3.5 w-3.5" />
                          60s Response Window
                        </span>
                        <span className="font-mono tabular-nums">{secs}s left</span>
                      </div>
                      <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-amber-100">
                        <div
                          className="h-full bg-[#D97706] transition-all"
                          style={{ width: `${Math.min(100, (secs / 60) * 100)}%` }}
                        />
                      </div>
                    </div>
                  )}
                </button>
              );
            })}
          </div>

          {selected && (
            <div className="space-y-4 lg:col-span-7">
              <div className="rounded-card border border-slate-200 bg-white p-5">
                <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-4">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-sm font-bold text-[#0F4C81]">
                        {selected.case_code}
                      </span>
                      <StatusBadge status={selected.status} />
                    </div>
                    <h2 className="mt-1 font-display text-xl font-bold text-slate-900">
                      {selected.patient.full_name}
                    </h2>
                    <p className="text-xs text-slate-500">
                      Phone: {selected.patient.phone} • Trigger: {selected.trigger_type}
                    </p>
                  </div>
                  <Link
                    to={`/hospital/cases/${selected.case_id}`}
                    className="rounded-md border border-[#0F4C81] px-3 py-1.5 text-xs font-semibold text-[#0F4C81] hover:bg-blue-50"
                  >
                    Open Case Details &amp; Billing
                  </Link>
                </div>

                <div className="mt-4 grid gap-3 sm:grid-cols-3">
                  <div className="rounded-md bg-slate-50 p-3">
                    <div className="text-[11px] font-semibold uppercase text-slate-500">
                      Blood Group
                    </div>
                    <div className="mt-1 font-display text-lg font-bold text-slate-900">
                      {selected.patient.blood_group ?? "N/A"}
                    </div>
                  </div>
                  <div className="rounded-md bg-slate-50 p-3">
                    <div className="text-[11px] font-semibold uppercase text-slate-500">
                      Allergies
                    </div>
                    <div className="mt-1 text-sm font-medium text-slate-800">
                      {selected.patient.allergies ?? "None reported"}
                    </div>
                  </div>
                  <div className="rounded-md bg-slate-50 p-3">
                    <div className="flex items-center justify-between">
                      <span className="text-[11px] font-semibold uppercase text-slate-500">
                        Vitals (MAX30102)
                      </span>
                      {selected.vitals?.is_simulated && <SimulatedBadge />}
                    </div>
                    <div className="mt-1 flex items-center gap-2 font-mono text-sm font-semibold text-slate-900 tabular-nums">
                      <HeartPulse className="h-4 w-4 text-[#DC2626]" />
                      <span>
                        HR: {selected.vitals?.heart_rate_bpm ?? "—"} bpm | SpO₂:{" "}
                        {selected.vitals?.spo2_pct ?? "—"}%
                      </span>
                    </div>
                  </div>
                </div>

                <div className="mt-4">
                  <EmergencyMap markers={mapMarkers} heightClass="h-64" />
                </div>

                {selected.status === "HOSPITAL_NOTIFIED" && (
                  <div className="mt-4 space-y-3 border-t border-slate-100 pt-4">
                    {remaining !== null && (
                      <p className="text-xs font-medium text-[#D97706]">
                        Escalates automatically in{" "}
                        <span className="font-mono font-bold tabular-nums">{remaining}s</span> if
                        unaccepted.
                      </p>
                    )}
                    <div className="flex flex-wrap items-center gap-3">
                      <button
                        type="button"
                        disabled={actionBusy}
                        onClick={() => handleAccept(selected.case_id)}
                        className="inline-flex items-center gap-2 rounded-md bg-[#059669] px-5 py-2.5 text-sm font-semibold text-white hover:bg-emerald-700 disabled:opacity-60"
                      >
                        <CheckCircle2 className="h-4 w-4" />
                        Accept Case &amp; Dispatch Ambulance
                      </button>

                      <div className="flex flex-1 items-center gap-2">
                        <input
                          type="text"
                          value={declineReason}
                          onChange={(e) => setDeclineReason(e.target.value)}
                          placeholder="Decline reason"
                          className="min-w-[160px] flex-1 rounded-md border border-slate-300 px-3 py-2 text-xs"
                        />
                        <button
                          type="button"
                          disabled={actionBusy}
                          onClick={() => handleDecline(selected.case_id)}
                          className="inline-flex items-center gap-1.5 rounded-md border border-[#DC2626] px-4 py-2 text-sm font-semibold text-[#DC2626] hover:bg-red-50 disabled:opacity-60"
                        >
                          <XCircle className="h-4 w-4" />
                          Decline
                        </button>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </AppShell>
  );
}
