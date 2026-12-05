import { AppShell } from "../shared/design/AppShell";

export function RolePlaceholderPage({
  roleTitle,
  milestoneNote,
}: {
  roleTitle: string;
  milestoneNote: string;
}) {
  return (
    <AppShell title={roleTitle} subtitle="CSP Emergency Response Platform" isSimulated>
      <div className="rounded-card border border-slate-200 bg-white p-8 text-center">
        <h2 className="font-display text-lg font-bold text-slate-900">{roleTitle}</h2>
        <p className="mt-2 text-sm text-slate-600">{milestoneNote}</p>
      </div>
    </AppShell>
  );
}
