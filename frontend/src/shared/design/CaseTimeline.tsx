import type { CaseEventResponse, LocationSource } from "../types/api";

const LOCATION_SOURCE_LABELS: Record<LocationSource, string> = {
  WRISTBAND_GPS: "Wristband GPS",
  PWA_LAST_KNOWN: "Phone last-known location",
  HOME_ADDRESS: "Home address",
};

export function CaseTimeline({
  events,
  locationSource,
}: {
  events: CaseEventResponse[];
  locationSource?: LocationSource;
}) {
  if (events.length === 0) {
    return <p className="text-sm text-slate-500">No case events recorded yet.</p>;
  }

  return (
    <div className="space-y-3">
      {locationSource && (
        <div className="rounded-md bg-slate-50 px-3 py-1.5 text-xs text-slate-700">
          <span className="font-semibold text-slate-900">Resolved Location Source:</span>{" "}
          {LOCATION_SOURCE_LABELS[locationSource]}
        </div>
      )}
      <ol className="relative space-y-4 border-l-2 border-slate-200 pl-4">
        {events.map((evt) => (
          <li key={evt.id} className="relative">
            <span className="absolute -left-[21px] top-1.5 h-2.5 w-2.5 rounded-full bg-[#0F4C81] ring-4 ring-white" />
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-mono text-xs font-semibold text-[#0F4C81]">{evt.to_status}</span>
              <span className="font-mono text-xs text-slate-500 tabular-nums">
                {new Date(evt.created_at).toLocaleTimeString()}
              </span>
            </div>
            {evt.message && <p className="mt-0.5 text-sm text-slate-700">{evt.message}</p>}
            <p className="mt-0.5 font-mono text-[11px] text-slate-400">
              Actor: {evt.actor_type}
            </p>
          </li>
        ))}
      </ol>
    </div>
  );
}
