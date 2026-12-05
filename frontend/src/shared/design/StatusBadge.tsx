import type { CaseStatus } from "../types/api";

const STATUS_STYLES: Record<CaseStatus, string> = {
  ALERT_RECEIVED: "bg-[#FEE2E2] text-[#DC2626] border-red-200",
  HOSPITAL_NOTIFIED: "bg-[#FEE2E2] text-[#DC2626] border-red-200",
  HOSPITAL_ACCEPTED: "bg-[#FEF3C7] text-[#D97706] border-amber-200",
  AMBULANCE_ASSIGNED: "bg-[#FEF3C7] text-[#D97706] border-amber-200",
  EN_ROUTE: "bg-[#FEF3C7] text-[#D97706] border-amber-200",
  ARRIVED: "bg-[#D1FAE5] text-[#059669] border-emerald-200",
  AT_HOSPITAL: "bg-[#D1FAE5] text-[#059669] border-emerald-200",
  CLOSED: "bg-[#D1FAE5] text-[#059669] border-emerald-200",
  FALSE_ALARM: "bg-slate-100 text-slate-600 border-slate-200",
};

export function StatusBadge({ status }: { status: CaseStatus }) {
  return (
    <span
      className={`inline-flex items-center rounded border px-2 py-0.5 font-mono text-xs font-semibold tracking-wide ${STATUS_STYLES[status]}`}
    >
      {status}
    </span>
  );
}
