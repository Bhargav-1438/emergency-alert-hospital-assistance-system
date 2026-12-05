import { Clock, Home, User } from "lucide-react";
import { NavLink } from "react-router-dom";

const TABS = [
  { to: "/patient", label: "Home", icon: Home, end: true },
  { to: "/patient/history", label: "History", icon: Clock, end: false },
  { to: "/patient/profile", label: "Profile", icon: User, end: false },
];

export function PatientNav() {
  return (
    <nav
      aria-label="Patient Navigation"
      className="fixed bottom-0 left-0 right-0 z-30 border-t border-slate-200 bg-white"
    >
      <div className="mx-auto grid max-w-lg grid-cols-3">
        {TABS.map(({ to, label, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            className={({ isActive }) =>
              `flex flex-col items-center justify-center gap-1 py-2.5 text-xs font-medium transition ${
                isActive ? "text-[#0F4C81] font-semibold" : "text-slate-500 hover:text-slate-800"
              }`
            }
          >
            <Icon className="h-5 w-5" />
            <span>{label}</span>
          </NavLink>
        ))}
      </div>
    </nav>
  );
}
