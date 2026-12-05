import { Activity, LogOut, Wifi, WifiOff } from "lucide-react";
import type { ReactNode } from "react";
import { useAuth } from "../auth/AuthContext";
import { useWebSocket } from "../ws/WebSocketProvider";
import { SimulatedBadge } from "./SimulatedBadge";

export function AppShell({
  title,
  subtitle,
  isSimulated = true,
  children,
}: {
  title: string;
  subtitle?: string;
  isSimulated?: boolean;
  children: ReactNode;
}) {
  const { user, logout } = useAuth();
  const { connected } = useWebSocket();

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-[#0F172A]">
      <header className="bg-[#0F4C81] text-white shadow-sm">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-white/15">
              <Activity className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="font-display text-base font-bold tracking-tight sm:text-lg">
                  {title}
                </h1>
                {isSimulated && <SimulatedBadge label="SIMULATED" />}
              </div>
              {subtitle && <p className="text-xs text-blue-100">{subtitle}</p>}
            </div>
          </div>

          <div className="flex items-center gap-3">
            <span
              className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ${
                connected
                  ? "bg-emerald-500/20 text-emerald-100"
                  : "bg-amber-500/20 text-amber-100"
              }`}
            >
              {connected ? <Wifi className="h-3.5 w-3.5" /> : <WifiOff className="h-3.5 w-3.5" />}
              {connected ? "Connected" : "Reconnecting"}
            </span>

            {user && (
              <div className="flex items-center gap-2 border-l border-white/20 pl-3">
                <span className="hidden text-xs text-blue-100 sm:inline">
                  {user.full_name} ({user.role})
                </span>
                <button
                  type="button"
                  onClick={logout}
                  className="inline-flex items-center gap-1 rounded-md bg-white/10 px-2.5 py-1.5 text-xs font-medium hover:bg-white/20"
                >
                  <LogOut className="h-3.5 w-3.5" />
                  Sign out
                </button>
              </div>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-4 py-5 sm:px-6">{children}</main>
    </div>
  );
}
