import { useCallback, useEffect, useMemo, useState } from "react";
import { IndianRupee, ShieldAlert } from "lucide-react";
import { fetchCaseEvents, fetchCaseExpenses } from "../../shared/api/cases";
import { ApiError } from "../../shared/api/client";
import { fetchPatientCases } from "../../shared/api/patients";
import { AppShell } from "../../shared/design/AppShell";
import { CaseTimeline } from "../../shared/design/CaseTimeline";
import { SimulatedBadge } from "../../shared/design/SimulatedBadge";
import { StatusBadge } from "../../shared/design/StatusBadge";
import { EmergencyMap, type MapMarker } from "../../shared/maps/EmergencyMap";
import type {
  CaseDetailResponse,
  CaseEventResponse,
  CaseExpenseResponse,
} from "../../shared/types/api";
import { useWebSocket } from "../../shared/ws/WebSocketProvider";
import { PatientNav } from "./PatientNav";

export function PatientHistoryPage() {
  const { subscribe } = useWebSocket();
  const [cases, setCases] = useState<CaseDetailResponse[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [events, setEvents] = useState<CaseEventResponse[]>([]);
  const [expenses, setExpenses] = useState<CaseExpenseResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadCases = useCallback(async () => {
    try {
      const data = await fetchPatientCases();
      setCases(data);
      setSelectedId((prev) =>
        prev && data.some((c) => c.id === prev) ? prev : (data[0]?.id ?? null),
      );
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load case history.");
    } finally {
      setLoading(false);
    }
  }, []);

  const loadSelectedDetails = useCallback(async (caseId: string) => {
    try {
      const [ev, ex] = await Promise.all([fetchCaseEvents(caseId), fetchCaseExpenses(caseId)]);
      setEvents(ev);
      setExpenses(ex);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load case details.");
    }
  }, []);

  useEffect(() => {
    loadCases();
  }, [loadCases]);

  useEffect(() => {
    if (selectedId) {
      loadSelectedDetails(selectedId);
    }
  }, [selectedId, loadSelectedDetails]);

  useEffect(() => {
    return subscribe((msg) => {
      if (
        msg.event === "ws.reconnected" ||
        msg.event === "case.status_changed" ||
        msg.event === "ambulance.location_updated" ||
        msg.event === "case.expense_added"
      ) {
        loadCases();
        if (selectedId) {
          loadSelectedDetails(selectedId);
        }
      }
    });
  }, [loadCases, loadSelectedDetails, selectedId, subscribe]);

  const selected = useMemo(
    () => cases.find((c) => c.id === selectedId) ?? cases[0] ?? null,
    [cases, selectedId],
  );

  const mapMarkers: MapMarker[] = useMemo(() => {
    if (!selected) return [];
    const list: MapMarker[] = [
      {
        id: "incident",
        lat: selected.incident_lat,
        lng: selected.incident_lng,
        label: `Incident (${selected.location_source})`,
        color: "red",
      },
    ];
    if (selected.hospital) {
      const hospLabel =
        selected.hospital.is_simulated &&
        !selected.hospital.name.toLowerCase().includes("simulated")
          ? `${selected.hospital.name} (Simulated)`
          : selected.hospital.name;
      list.push({
        id: "hospital",
        lat: selected.hospital.lat,
        lng: selected.hospital.lng,
        label: hospLabel,
        color: "navy",
      });
    }
    if (
      selected.ambulance &&
      selected.ambulance.current_lat !== null &&
      selected.ambulance.current_lng !== null
    ) {
      list.push({
        id: "ambulance",
        lat: selected.ambulance.current_lat,
        lng: selected.ambulance.current_lng,
        label: `${selected.ambulance.vehicle_number} (${selected.ambulance.status})`,
        color: "amber",
      });
    }
    return list;
  }, [selected]);

  const totalInr = expenses.reduce((sum, item) => sum + item.amount_cents, 0) / 100;

  return (
    <AppShell title="Live Tracking & History" subtitle="Emergency Cases & Expenses" isSimulated>
      <div className="mx-auto max-w-lg space-y-4 pb-20">
        {error && (
          <div className="flex items-center gap-2 rounded-card border border-red-200 bg-[#FEE2E2] px-4 py-3 text-sm text-[#DC2626]">
            <ShieldAlert className="h-5 w-5 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {loading ? (
          <div className="rounded-card border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
            Loading case history...
          </div>
        ) : cases.length === 0 ? (
          <div className="rounded-card border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
            No emergency cases recorded for your profile.
          </div>
        ) : (
          <>
            <div className="space-y-2">
              {cases.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  onClick={() => setSelectedId(c.id)}
                  className={`w-full rounded-card border p-3.5 text-left transition ${
                    selected?.id === c.id
                      ? "border-[#0F4C81] bg-white ring-2 ring-[#0F4C81]/20"
                      : "border-slate-200 bg-white"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-sm font-bold text-[#0F4C81]">
                      {c.case_code}
                    </span>
                    <StatusBadge status={c.status} />
                  </div>
                  <p className="mt-1 text-xs text-slate-500">
                    {new Date(c.created_at).toLocaleString()} • {c.trigger_type}
                  </p>
                </button>
              ))}
            </div>

            {selected && (
              <>
                <div className="rounded-card border border-slate-200 bg-white p-4">
                  <div className="mb-2 flex items-center justify-between">
                    <h2 className="font-display text-sm font-bold text-slate-900">
                      Case Map ({selected.case_code})
                    </h2>
                    {(selected.hospital?.is_simulated || selected.ambulance?.is_simulated) && (
                      <SimulatedBadge />
                    )}
                  </div>
                  <EmergencyMap markers={mapMarkers} heightClass="h-56" />
                </div>

                <div className="rounded-card border border-slate-200 bg-white p-4">
                  <h2 className="mb-3 font-display text-sm font-bold text-slate-900">
                    Event Timeline
                  </h2>
                  <CaseTimeline events={events} locationSource={selected.location_source} />
                </div>

                <div className="rounded-card border border-slate-200 bg-white p-4">
                  <div className="flex items-center justify-between">
                    <h2 className="font-display text-sm font-bold text-slate-900">
                      INR Expense Summary
                    </h2>
                    <span className="inline-flex items-center gap-1 font-mono text-sm font-bold text-[#0F4C81] tabular-nums">
                      <IndianRupee className="h-4 w-4" />
                      {totalInr.toFixed(2)} INR
                    </span>
                  </div>
                  {expenses.length === 0 ? (
                    <p className="mt-2 text-xs text-slate-500">No expenses recorded yet.</p>
                  ) : (
                    <ul className="mt-3 divide-y divide-slate-100 text-xs">
                      {expenses.map((exp) => (
                        <li key={exp.id} className="flex items-center justify-between py-2">
                          <div>
                            <div className="font-medium text-slate-800">{exp.description}</div>
                            <div className="font-mono text-[10px] text-slate-500">
                              {exp.category}
                            </div>
                          </div>
                          <span className="font-mono font-semibold tabular-nums">
                            ₹{(exp.amount_cents / 100).toFixed(2)}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </>
            )}
          </>
        )}
      </div>
      <PatientNav />
    </AppShell>
  );
}
