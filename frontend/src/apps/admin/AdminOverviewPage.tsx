import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Building2,
  Search,
  ShieldAlert,
  Truck,
} from "lucide-react";
import {
  fetchAdminAmbulances,
  fetchAdminCases,
  fetchAdminHospitals,
} from "../../shared/api/admin";
import { fetchCaseEvents } from "../../shared/api/cases";
import { ApiError } from "../../shared/api/client";
import { AppShell } from "../../shared/design/AppShell";
import { CaseTimeline } from "../../shared/design/CaseTimeline";
import { SimulatedBadge } from "../../shared/design/SimulatedBadge";
import { StatusBadge } from "../../shared/design/StatusBadge";
import { EmergencyMap, type MapMarker } from "../../shared/maps/EmergencyMap";
import type {
  AdminAmbulanceSummary,
  AdminHospitalSummary,
  CaseDetailResponse,
  CaseEventResponse,
  CaseStatus,
  WsEnvelope,
} from "../../shared/types/api";
import { useWebSocket } from "../../shared/ws/WebSocketProvider";

const TERMINAL_STATUSES = new Set<CaseStatus>(["CLOSED", "FALSE_ALARM"]);
const CRITICAL_STATUSES = new Set<CaseStatus>(["ALERT_RECEIVED", "HOSPITAL_NOTIFIED"]);

interface StreamEntry {
  key: string;
  event: string;
  caseId: string | null;
  timestamp: string;
  summary: string;
}

export function AdminOverviewPage() {
  const { subscribe } = useWebSocket();

  const [cases, setCases] = useState<CaseDetailResponse[]>([]);
  const [hospitals, setHospitals] = useState<AdminHospitalSummary[]>([]);
  const [ambulances, setAmbulances] = useState<AdminAmbulanceSummary[]>([]);
  const [selectedCaseId, setSelectedCaseId] = useState<string | null>(null);
  const [selectedEvents, setSelectedEvents] = useState<CaseEventResponse[]>([]);

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [escalationAlert, setEscalationAlert] = useState<string | null>(null);
  const [eventStream, setEventStream] = useState<StreamEntry[]>([]);

  const loadAll = useCallback(async () => {
    try {
      const [c, h, a] = await Promise.all([
        fetchAdminCases(),
        fetchAdminHospitals(),
        fetchAdminAmbulances(),
      ]);
      setCases(c);
      setHospitals(h);
      setAmbulances(a);
      setSelectedCaseId((prev) =>
        prev && c.some((item) => item.id === prev) ? prev : (c[0]?.id ?? null),
      );
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load admin overview.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (!selectedCaseId) {
      setSelectedEvents([]);
      return;
    }
    fetchCaseEvents(selectedCaseId)
      .then(setSelectedEvents)
      .catch(() => setSelectedEvents([]));
  }, [selectedCaseId]);

  useEffect(() => {
    return subscribe((msg: WsEnvelope) => {
      if (msg.event === "ws.reconnected") {
        loadAll();
        return;
      }

      if (msg.event === "dispatch.ambulance_unavailable") {
        setEscalationAlert(
          `${String(msg.data?.case_code ?? "Case")}: ${String(
            msg.data?.reason ?? "No available ambulance found in dispatch pool",
          )}`,
        );
      }

      if (
        msg.event === "case.status_changed" ||
        msg.event === "ambulance.location_updated" ||
        msg.event === "dispatch.ambulance_unavailable"
      ) {
        const ts = msg.timestamp ?? new Date().toISOString();
        const key = `${msg.event}:${msg.case_id ?? ""}:${ts}`;
        const summary =
          msg.event === "case.status_changed"
            ? `${String(msg.data?.case_code ?? "")} → ${String(msg.data?.to_status ?? "")}`
            : msg.event === "ambulance.location_updated"
              ? `Unit ${String(msg.data?.ambulance_id ?? "").slice(0, 8)} GPS updated`
              : `${String(msg.data?.case_code ?? "")}: Ambulance unavailable`;

        setEventStream((prev) => {
          if (prev.some((e) => e.key === key)) return prev;
          return [{ key, event: msg.event, caseId: msg.case_id ?? null, timestamp: ts, summary }, ...prev].slice(0, 30);
        });

        loadAll();
        if (selectedCaseId && msg.case_id === selectedCaseId) {
          fetchCaseEvents(selectedCaseId).then(setSelectedEvents).catch(() => {});
        }
      }
    });
  }, [loadAll, selectedCaseId, subscribe]);

  const filteredCases = useMemo(() => {
    const q = search.trim().toLowerCase();
    return cases.filter((c) => {
      if (statusFilter !== "ALL" && c.status !== statusFilter) return false;
      if (!q) return true;
      return (
        c.case_code.toLowerCase().includes(q) ||
        (c.hospital?.name.toLowerCase().includes(q) ?? false) ||
        (c.ambulance?.vehicle_number.toLowerCase().includes(q) ?? false)
      );
    });
  }, [cases, search, statusFilter]);

  const selectedCase = useMemo(
    () => cases.find((c) => c.id === selectedCaseId) ?? null,
    [cases, selectedCaseId],
  );

  const metrics = useMemo(() => {
    const activeCases = cases.filter((c) => !TERMINAL_STATUSES.has(c.status));
    const criticalCases = cases.filter((c) => CRITICAL_STATUSES.has(c.status));
    const acceptingHospitals = hospitals.filter((h) => h.is_accepting_cases);
    const totalBeds = hospitals.reduce((acc, h) => acc + h.available_er_beds, 0);
    const availableAmbs = ambulances.filter((a) => a.status === "AVAILABLE");
    const totalEscalations = cases.reduce((acc, c) => acc + c.escalation_count, 0);
    return {
      activeCount: activeCases.length,
      criticalCount: criticalCases.length,
      acceptingHospitals: acceptingHospitals.length,
      totalHospitals: hospitals.length,
      totalBeds,
      availableAmbs: availableAmbs.length,
      totalAmbs: ambulances.length,
      totalEscalations,
    };
  }, [ambulances, cases, hospitals]);

  const mapMarkers: MapMarker[] = useMemo(() => {
    const markers: MapMarker[] = [];
    hospitals.forEach((h) => {
      markers.push({
        id: `h-${h.id}`,
        lat: h.lat,
        lng: h.lng,
        label: `${h.name} (${h.available_er_beds} ER beds)`,
        color: "navy",
      });
    });
    ambulances.forEach((a) => {
      if (a.current_lat !== null && a.current_lng !== null) {
        markers.push({
          id: `a-${a.id}`,
          lat: a.current_lat,
          lng: a.current_lng,
          label: `${a.vehicle_number} (${a.status})`,
          color: a.status === "AVAILABLE" ? "green" : "amber",
        });
      }
    });
    cases
      .filter((c) => !TERMINAL_STATUSES.has(c.status))
      .forEach((c) => {
        markers.push({
          id: `c-${c.id}`,
          lat: c.incident_lat,
          lng: c.incident_lng,
          label: `${c.case_code} (${c.status})`,
          color: "red",
        });
      });
    return markers;
  }, [ambulances, cases, hospitals]);

  return (
    <AppShell
      title="Network Escalation & Fleet Monitor"
      subtitle="Admin Operations Overview — Guntur Dispatch Network"
      isSimulated={hospitals.some((h) => h.is_simulated) || ambulances.some((a) => a.is_simulated)}
    >
      {escalationAlert && (
        <div className="mb-4 flex items-center justify-between gap-2 rounded-card border border-amber-300 bg-[#FEF3C7] px-4 py-3 text-sm font-medium text-[#D97706]">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-5 w-5 shrink-0" />
            <span>{escalationAlert}</span>
          </div>
          <button
            type="button"
            onClick={() => setEscalationAlert(null)}
            className="text-xs font-semibold underline"
          >
            Dismiss
          </button>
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
          Loading network operations...
        </div>
      ) : (
        <div className="space-y-5">
          {/* KPI Row */}
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-card border border-slate-200 bg-white p-4">
              <div className="flex items-center justify-between text-xs font-semibold uppercase text-slate-500">
                <span>Active Cases</span>
                <Activity className="h-4 w-4 text-[#0F4C81]" />
              </div>
              <div className="mt-2 font-display text-2xl font-bold text-slate-900 tabular-nums">
                {metrics.activeCount}
              </div>
              <p className="mt-1 text-xs text-[#DC2626] font-medium">
                {metrics.criticalCount} awaiting hospital response
              </p>
            </div>

            <div className="rounded-card border border-slate-200 bg-white p-4">
              <div className="flex items-center justify-between text-xs font-semibold uppercase text-slate-500">
                <span>Hospitals</span>
                <SimulatedBadge />
              </div>
              <div className="mt-2 font-display text-2xl font-bold text-slate-900 tabular-nums">
                {metrics.acceptingHospitals} / {metrics.totalHospitals}
              </div>
              <p className="mt-1 text-xs text-slate-500">
                Accepting • {metrics.totalBeds} ER beds reported
              </p>
            </div>

            <div className="rounded-card border border-slate-200 bg-white p-4">
              <div className="flex items-center justify-between text-xs font-semibold uppercase text-slate-500">
                <span>Ambulance Fleet</span>
                <SimulatedBadge />
              </div>
              <div className="mt-2 font-display text-2xl font-bold text-slate-900 tabular-nums">
                {metrics.availableAmbs} / {metrics.totalAmbs}
              </div>
              <p className="mt-1 text-xs text-[#059669] font-medium">Units currently AVAILABLE</p>
            </div>

            <div className="rounded-card border border-slate-200 bg-white p-4">
              <div className="flex items-center justify-between text-xs font-semibold uppercase text-slate-500">
                <span>Total Escalations</span>
                <AlertTriangle className="h-4 w-4 text-[#D97706]" />
              </div>
              <div className="mt-2 font-display text-2xl font-bold text-slate-900 tabular-nums">
                {metrics.totalEscalations}
              </div>
              <p className="mt-1 text-xs text-slate-500">Recorded across {cases.length} total cases</p>
            </div>
          </div>

          {/* Main Split View */}
          <div className="grid gap-5 lg:grid-cols-12">
            {/* Left: Cases Table + Selected Case Timeline */}
            <div className="space-y-4 lg:col-span-7">
              <div className="rounded-card border border-slate-200 bg-white p-4">
                <div className="flex flex-wrap items-center justify-between gap-2 pb-3">
                  <h2 className="font-display text-sm font-bold uppercase tracking-wider text-slate-500">
                    Emergency Cases ({filteredCases.length})
                  </h2>
                  <div className="flex flex-wrap gap-2">
                    <div className="relative">
                      <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-slate-400" />
                      <input
                        type="text"
                        value={search}
                        onChange={(e) => setSearch(e.target.value)}
                        placeholder="Search code, hospital, unit..."
                        className="rounded-md border border-slate-300 py-1.5 pl-8 pr-2.5 text-xs"
                      />
                    </div>
                    <select
                      value={statusFilter}
                      onChange={(e) => setStatusFilter(e.target.value)}
                      className="rounded-md border border-slate-300 px-2.5 py-1.5 text-xs"
                    >
                      <option value="ALL">All Statuses</option>
                      <option value="ALERT_RECEIVED">ALERT_RECEIVED</option>
                      <option value="HOSPITAL_NOTIFIED">HOSPITAL_NOTIFIED</option>
                      <option value="HOSPITAL_ACCEPTED">HOSPITAL_ACCEPTED</option>
                      <option value="AMBULANCE_ASSIGNED">AMBULANCE_ASSIGNED</option>
                      <option value="EN_ROUTE">EN_ROUTE</option>
                      <option value="ARRIVED">ARRIVED</option>
                      <option value="AT_HOSPITAL">AT_HOSPITAL</option>
                      <option value="CLOSED">CLOSED</option>
                      <option value="FALSE_ALARM">FALSE_ALARM</option>
                    </select>
                  </div>
                </div>

                {filteredCases.length === 0 ? (
                  <p className="py-6 text-center text-sm text-slate-500">
                    No emergency cases match the current filter.
                  </p>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="border-b border-slate-200 uppercase text-slate-500">
                          <th className="py-2 pr-2">Case</th>
                          <th className="py-2 pr-2">Status</th>
                          <th className="py-2 pr-2">Hospital</th>
                          <th className="py-2 pr-2">Unit</th>
                          <th className="py-2 text-right">Esc</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {filteredCases.map((c) => (
                          <tr
                            key={c.id}
                            onClick={() => setSelectedCaseId(c.id)}
                            className={`cursor-pointer hover:bg-slate-50 ${
                              selectedCaseId === c.id ? "bg-blue-50/60" : ""
                            }`}
                          >
                            <td className="py-2.5 pr-2 font-mono font-bold text-[#0F4C81]">
                              {c.case_code}
                            </td>
                            <td className="py-2.5 pr-2">
                              <StatusBadge status={c.status} />
                            </td>
                            <td className="py-2.5 pr-2 text-slate-700">
                              {c.hospital?.name ?? "Unassigned"}
                            </td>
                            <td className="py-2.5 pr-2 font-mono text-slate-700">
                              {c.ambulance?.vehicle_number ?? "—"}
                            </td>
                            <td className="py-2.5 text-right font-mono tabular-nums">
                              {c.escalation_count}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              {selectedCase && (
                <div className="rounded-card border border-slate-200 bg-white p-4">
                  <div className="mb-3 flex items-center justify-between">
                    <h3 className="font-display text-sm font-bold text-slate-900">
                      Audit Timeline — {selectedCase.case_code}
                    </h3>
                    <span className="font-mono text-xs text-slate-500">
                      {selectedCase.incident_lat.toFixed(4)}, {selectedCase.incident_lng.toFixed(4)}
                    </span>
                  </div>
                  <CaseTimeline events={selectedEvents} />
                </div>
              )}
            </div>

            {/* Right: Network Map + Simulated Hospitals/Ambulances + WS Event Stream */}
            <div className="space-y-4 lg:col-span-5">
              <div className="rounded-card border border-slate-200 bg-white p-4">
                <div className="mb-2 flex items-center justify-between">
                  <h2 className="font-display text-sm font-bold uppercase tracking-wider text-slate-500">
                    Guntur Network Map
                  </h2>
                  <SimulatedBadge />
                </div>
                <EmergencyMap markers={mapMarkers} heightClass="h-60" />
              </div>

              <div className="rounded-card border border-slate-200 bg-white p-4">
                <div className="mb-2 flex items-center gap-2">
                  <Building2 className="h-4 w-4 text-[#0F4C81]" />
                  <h2 className="font-display text-sm font-bold text-slate-900">
                    Hospitals ({hospitals.length})
                  </h2>
                </div>
                <ul className="divide-y divide-slate-100 text-xs">
                  {hospitals.map((h) => (
                    <li key={h.id} className="flex items-center justify-between py-2">
                      <div>
                        <div className="flex items-center gap-1.5 font-medium text-slate-800">
                          <span>{h.name}</span>
                          {h.is_simulated && <SimulatedBadge />}
                        </div>
                        <div className="text-slate-500">
                          {h.is_accepting_cases ? "Accepting" : "Paused"} • {h.available_er_beds} ER
                          beds
                        </div>
                      </div>
                    </li>
                  ))}
                </ul>
              </div>

              <div className="rounded-card border border-slate-200 bg-white p-4">
                <div className="mb-2 flex items-center gap-2">
                  <Truck className="h-4 w-4 text-[#0F4C81]" />
                  <h2 className="font-display text-sm font-bold text-slate-900">
                    Ambulances ({ambulances.length})
                  </h2>
                </div>
                <ul className="divide-y divide-slate-100 text-xs">
                  {ambulances.map((a) => (
                    <li key={a.id} className="flex items-center justify-between py-2">
                      <div>
                        <div className="flex items-center gap-1.5 font-mono font-semibold text-slate-800">
                          <span>{a.vehicle_number}</span>
                          {a.is_simulated && <SimulatedBadge />}
                        </div>
                        <div className="text-slate-500">
                          {a.driver_user_id ? "Driver Linked" : "No Driver"}
                          {a.current_lat !== null && a.current_lng !== null
                            ? ` • ${a.current_lat.toFixed(4)}, ${a.current_lng.toFixed(4)}`
                            : " • No GPS"}
                        </div>
                      </div>
                      <span className="font-mono text-[11px] font-semibold text-slate-700">
                        {a.status}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>

              <div className="rounded-card border border-slate-200 bg-white p-4">
                <h2 className="mb-2 font-display text-sm font-bold text-slate-900">
                  Live WebSocket Event Stream
                </h2>
                {eventStream.length === 0 ? (
                  <p className="text-xs text-slate-500">Listening for real-time events...</p>
                ) : (
                  <ul className="max-h-48 space-y-1.5 overflow-y-auto font-mono text-[11px]">
                    {eventStream.map((ev) => (
                      <li key={ev.key} className="rounded bg-slate-50 px-2.5 py-1.5 text-slate-700">
                        <span className="font-semibold text-[#0F4C81]">{ev.event}</span> —{" "}
                        {ev.summary}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </AppShell>
  );
}
