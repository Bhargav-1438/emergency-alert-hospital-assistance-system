import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { Activity, ShieldAlert } from "lucide-react";
import { ApiError } from "../../shared/api/client";
import { roleHomePath, useAuth } from "../../shared/auth/AuthContext";
import { SimulatedBadge } from "../../shared/design/SimulatedBadge";

const DEMO_ACCOUNTS = [
  { label: "Hospital ER (Guntur General)", email: "er.gunturgeneral@sim.csp.local" },
  { label: "Driver (AP07-SIM-101)", email: "driver.101@sim.csp.local" },
  { label: "Patient (Karthikeya)", email: "patient.demo@sim.csp.local" },
  { label: "Admin (Network Ops)", email: "admin@sim.csp.local" },
];

export function LoginPage() {
  const { login, register } = useAuth();
  const navigate = useNavigate();

  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [role, setRole] = useState<"patient" | "driver">("patient");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const user =
        mode === "login"
          ? await login(email, password)
          : await register({ email, password, full_name: fullName, phone, role });
      navigate(roleHomePath(user.role), { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Authentication failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#F8FAFC] px-4 py-10">
      <div className="w-full max-w-md rounded-card border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex items-center justify-between border-b border-slate-100 pb-4">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-[#0F4C81] text-white">
              <Activity className="h-5 w-5" />
            </div>
            <div>
              <h1 className="font-display text-lg font-bold text-slate-900">
                CSP Emergency Response
              </h1>
              <p className="text-xs text-slate-500">Guntur Triage &amp; Dispatch Portal</p>
            </div>
          </div>
          <SimulatedBadge label="SIMULATED" />
        </div>

        <div className="mt-4 grid grid-cols-2 gap-1 rounded-lg bg-slate-100 p-1 text-sm font-medium">
          <button
            type="button"
            onClick={() => setMode("login")}
            className={`rounded-md py-1.5 ${
              mode === "login" ? "bg-white text-[#0F4C81] shadow-sm" : "text-slate-600"
            }`}
          >
            Sign In
          </button>
          <button
            type="button"
            onClick={() => setMode("register")}
            className={`rounded-md py-1.5 ${
              mode === "register" ? "bg-white text-[#0F4C81] shadow-sm" : "text-slate-600"
            }`}
          >
            Register
          </button>
        </div>

        {error && (
          <div className="mt-4 flex items-center gap-2 rounded-md border border-red-200 bg-[#FEE2E2] px-3 py-2 text-xs text-[#DC2626]">
            <ShieldAlert className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="mt-4 space-y-3">
          {mode === "register" && (
            <>
              <div>
                <label className="block text-xs font-medium text-slate-700">Full Name</label>
                <input
                  type="text"
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-[#0F4C81] focus:outline-none"
                />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-xs font-medium text-slate-700">Phone</label>
                  <input
                    type="text"
                    required
                    value={phone}
                    onChange={(e) => setPhone(e.target.value)}
                    placeholder="+919848000001"
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-[#0F4C81] focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700">Role</label>
                  <select
                    value={role}
                    onChange={(e) => setRole(e.target.value as "patient" | "driver")}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-[#0F4C81] focus:outline-none"
                  >
                    <option value="patient">Patient / Family</option>
                    <option value="driver">Ambulance Driver</option>
                  </select>
                </div>
              </div>
            </>
          )}

          <div>
            <label className="block text-xs font-medium text-slate-700">Email</label>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="er.gunturgeneral@sim.csp.local"
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-[#0F4C81] focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700">Password</label>
            <input
              type="password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-[#0F4C81] focus:outline-none"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-md bg-[#0F4C81] py-2.5 text-sm font-semibold text-white hover:bg-[#0A355C] disabled:opacity-60"
          >
            {submitting
              ? "Authenticating..."
              : mode === "login"
                ? "Sign In to Portal"
                : "Create Account"}
          </button>
        </form>

        <div className="mt-6 border-t border-slate-100 pt-4">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            Development Quick-Fill (Simulated Demo Accounts)
          </p>
          <div className="mt-2 grid grid-cols-2 gap-2">
            {DEMO_ACCOUNTS.map((acct) => (
              <button
                key={acct.email}
                type="button"
                onClick={() => {
                  setMode("login");
                  setEmail(acct.email);
                  setPassword("DevPassword!123");
                }}
                className="rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-left text-xs hover:border-[#0F4C81] hover:bg-blue-50/40"
              >
                <div className="font-medium text-slate-800">{acct.label}</div>
                <div className="truncate font-mono text-[10px] text-slate-500">{acct.email}</div>
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
