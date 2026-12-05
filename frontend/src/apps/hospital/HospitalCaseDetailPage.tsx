import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, CheckCircle2, IndianRupee, Plus, ShieldAlert, XCircle } from "lucide-react";
import {
  createCaseExpense,
  fetchCaseDetail,
  fetchCaseEvents,
  fetchCaseExpenses,
} from "../../shared/api/cases";
import { ApiError } from "../../shared/api/client";
import { updateHospitalCaseStatus } from "../../shared/api/hospitals";
import { AppShell } from "../../shared/design/AppShell";
import { CaseTimeline } from "../../shared/design/CaseTimeline";
import { SimulatedBadge } from "../../shared/design/SimulatedBadge";
import { StatusBadge } from "../../shared/design/StatusBadge";
import type {
  CaseDetailResponse,
  CaseEventResponse,
  CaseExpenseResponse,
  ExpenseCategory,
} from "../../shared/types/api";
import { useWebSocket } from "../../shared/ws/WebSocketProvider";

export function HospitalCaseDetailPage() {
  const { caseId } = useParams<{ caseId: string }>();
  const { subscribe } = useWebSocket();

  const [detail, setDetail] = useState<CaseDetailResponse | null>(null);
  const [events, setEvents] = useState<CaseEventResponse[]>([]);
  const [expenses, setExpenses] = useState<CaseExpenseResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [notes, setNotes] = useState("");
  const [category, setCategory] = useState<ExpenseCategory>("EMERGENCY_TRIAGE");
  const [description, setDescription] = useState("");
  const [amountInr, setAmountInr] = useState("");
  const [busy, setBusy] = useState(false);

  const loadAll = useCallback(async () => {
    if (!caseId) return;
    try {
      const [d, ev, ex] = await Promise.all([
        fetchCaseDetail(caseId),
        fetchCaseEvents(caseId),
        fetchCaseExpenses(caseId),
      ]);
      setDetail(d);
      setEvents(ev);
      setExpenses(ex);
      setNotes(d.notes ?? "");
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load case details.");
    } finally {
      setLoading(false);
    }
  }, [caseId]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  useEffect(() => {
    return subscribe((msg) => {
      if (msg.event === "ws.reconnected" || msg.case_id === caseId) {
        loadAll();
      }
    });
  }, [caseId, loadAll, subscribe]);

  const handleAddExpense = async (e: FormEvent) => {
    e.preventDefault();
    if (!caseId) return;
    const parsed = Number.parseFloat(amountInr);
    if (Number.isNaN(parsed) || parsed < 0) {
      setError("Enter a valid non-negative INR amount.");
      return;
    }
    setBusy(true);
    try {
      await createCaseExpense(caseId, {
        category,
        description,
        amount_cents: Math.round(parsed * 100),
        currency: "INR",
      });
      setDescription("");
      setAmountInr("");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to record expense.");
    } finally {
      setBusy(false);
    }
  };

  const handleStatusChange = async (status: "CLOSED" | "FALSE_ALARM") => {
    if (!caseId) return;
    setBusy(true);
    try {
      await updateHospitalCaseStatus(caseId, status, notes || undefined);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update case status.");
    } finally {
      setBusy(false);
    }
  };

  const totalInr = expenses.reduce((sum, item) => sum + item.amount_cents, 0) / 100;

  return (
    <AppShell
      title="Case Management & Billing"
      subtitle={detail ? `Case ${detail.case_code}` : "Loading case..."}
      isSimulated={detail?.hospital?.is_simulated ?? true}
    >
      <div className="mb-4">
        <Link
          to="/hospital"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-[#0F4C81] hover:underline"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to Triage Queue
        </Link>
      </div>

      {error && (
        <div className="mb-4 flex items-center gap-2 rounded-card border border-red-200 bg-[#FEE2E2] px-4 py-3 text-sm text-[#DC2626]">
          <ShieldAlert className="h-5 w-5 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {loading || !detail ? (
        <div className="rounded-card border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          Loading case record...
        </div>
      ) : (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-4 rounded-card border border-slate-200 bg-white p-5">
            <div>
              <div className="flex items-center gap-2">
                <span className="font-mono text-base font-bold text-[#0F4C81]">
                  {detail.case_code}
                </span>
                <StatusBadge status={detail.status} />
              </div>
              <p className="mt-1 text-xs text-slate-500">
                Incident: {detail.incident_lat.toFixed(4)}, {detail.incident_lng.toFixed(4)} (
                {detail.location_source})
              </p>
            </div>

            {detail.ambulance && (
              <div className="flex items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-xs">
                <span className="font-mono font-semibold text-slate-900">
                  {detail.ambulance.vehicle_number}
                </span>
                <span className="text-slate-600">({detail.ambulance.status})</span>
                {detail.ambulance.is_simulated && <SimulatedBadge />}
              </div>
            )}
          </div>

          <div className="grid gap-5 lg:grid-cols-12">
            <div className="rounded-card border border-slate-200 bg-white p-5 lg:col-span-5">
              <h2 className="mb-4 font-display text-sm font-bold uppercase tracking-wider text-slate-500">
                Case Audit Timeline
              </h2>
              <CaseTimeline events={events} />
            </div>

            <div className="space-y-5 lg:col-span-7">
              <div className="rounded-card border border-slate-200 bg-white p-5">
                <h2 className="font-display text-sm font-bold uppercase tracking-wider text-slate-500">
                  Clinical Disposition
                </h2>
                <textarea
                  rows={3}
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Enter treatment summary or clinical notes..."
                  className="mt-3 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-[#0F4C81] focus:outline-none"
                />
                <div className="mt-3 flex flex-wrap gap-3">
                  <button
                    type="button"
                    disabled={busy || detail.status !== "AT_HOSPITAL"}
                    onClick={() => handleStatusChange("CLOSED")}
                    className="inline-flex items-center gap-1.5 rounded-md bg-[#059669] px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                  >
                    <CheckCircle2 className="h-4 w-4" />
                    Close Case (Requires AT_HOSPITAL)
                  </button>
                  <button
                    type="button"
                    disabled={
                      busy ||
                      ["ARRIVED", "AT_HOSPITAL", "CLOSED", "FALSE_ALARM"].includes(detail.status)
                    }
                    onClick={() => handleStatusChange("FALSE_ALARM")}
                    className="inline-flex items-center gap-1.5 rounded-md border border-[#DC2626] px-4 py-2 text-sm font-semibold text-[#DC2626] hover:bg-red-50 disabled:opacity-50"
                  >
                    <XCircle className="h-4 w-4" />
                    Mark False Alarm
                  </button>
                </div>
              </div>

              <div className="rounded-card border border-slate-200 bg-white p-5">
                <div className="flex items-center justify-between">
                  <h2 className="font-display text-sm font-bold uppercase tracking-wider text-slate-500">
                    INR Expense Ledger
                  </h2>
                  <span className="inline-flex items-center gap-1 font-mono text-sm font-bold text-[#0F4C81] tabular-nums">
                    <IndianRupee className="h-4 w-4" />
                    {totalInr.toFixed(2)} INR
                  </span>
                </div>

                {expenses.length === 0 ? (
                  <p className="mt-3 text-sm text-slate-500">No expenses recorded yet.</p>
                ) : (
                  <table className="mt-3 w-full text-left text-sm">
                    <thead>
                      <tr className="border-b border-slate-200 text-xs uppercase text-slate-500">
                        <th className="py-2">Category</th>
                        <th className="py-2">Description</th>
                        <th className="py-2 text-right">Amount (INR)</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {expenses.map((exp) => (
                        <tr key={exp.id}>
                          <td className="py-2 font-mono text-xs text-slate-600">{exp.category}</td>
                          <td className="py-2 text-slate-800">{exp.description}</td>
                          <td className="py-2 text-right font-mono tabular-nums">
                            ₹{(exp.amount_cents / 100).toFixed(2)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}

                <form
                  onSubmit={handleAddExpense}
                  className="mt-4 grid gap-2 border-t border-slate-100 pt-4 sm:grid-cols-4"
                >
                  <select
                    value={category}
                    onChange={(e) => setCategory(e.target.value as ExpenseCategory)}
                    className="rounded-md border border-slate-300 px-2.5 py-2 text-xs"
                  >
                    <option value="EMERGENCY_TRIAGE">EMERGENCY_TRIAGE</option>
                    <option value="AMBULANCE">AMBULANCE</option>
                    <option value="MEDICATION">MEDICATION</option>
                    <option value="DIAGNOSTICS">DIAGNOSTICS</option>
                    <option value="OTHER">OTHER</option>
                  </select>
                  <input
                    type="text"
                    required
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                    placeholder="Description"
                    className="rounded-md border border-slate-300 px-2.5 py-2 text-xs sm:col-span-2"
                  />
                  <div className="flex gap-2">
                    <input
                      type="number"
                      step="0.01"
                      min="0"
                      required
                      value={amountInr}
                      onChange={(e) => setAmountInr(e.target.value)}
                      placeholder="INR"
                      className="w-full rounded-md border border-slate-300 px-2.5 py-2 text-xs"
                    />
                    <button
                      type="submit"
                      disabled={busy}
                      className="inline-flex shrink-0 items-center gap-1 rounded-md bg-[#0F4C81] px-3 py-2 text-xs font-semibold text-white hover:bg-[#0A355C]"
                    >
                      <Plus className="h-3.5 w-3.5" />
                      Add
                    </button>
                  </div>
                </form>
              </div>
            </div>
          </div>
        </div>
      )}
    </AppShell>
  );
}
