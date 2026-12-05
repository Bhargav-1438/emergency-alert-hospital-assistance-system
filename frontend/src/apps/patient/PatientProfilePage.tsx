import { useCallback, useEffect, useState, type FormEvent } from "react";
import { CheckCircle2, Plus, ShieldAlert, Trash2, Watch } from "lucide-react";
import { ApiError } from "../../shared/api/client";
import {
  createPatientContact,
  deletePatientContact,
  fetchMyDevices,
  fetchPatientContacts,
  fetchPatientProfile,
  registerPatientDevice,
  updatePatientProfile,
} from "../../shared/api/patients";
import { AppShell } from "../../shared/design/AppShell";
import { SimulatedBadge } from "../../shared/design/SimulatedBadge";
import type {
  DeviceSummaryResponse,
  EmergencyContactResponse,
  PatientProfileResponse,
} from "../../shared/types/api";
import { PatientNav } from "./PatientNav";

const BLOOD_GROUPS = ["", "A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"];

export function PatientProfilePage() {
  const [profile, setProfile] = useState<PatientProfileResponse | null>(null);
  const [contacts, setContacts] = useState<EmergencyContactResponse[]>([]);
  const [devices, setDevices] = useState<DeviceSummaryResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Profile form state
  const [bloodGroup, setBloodGroup] = useState("");
  const [allergies, setAllergies] = useState("");
  const [conditions, setConditions] = useState("");
  const [homeAddress, setHomeAddress] = useState("");

  // New contact form
  const [cName, setCName] = useState("");
  const [cRel, setCRel] = useState("");
  const [cPhone, setCPhone] = useState("");
  const [cTelegram, setCTelegram] = useState("");

  // Device registration
  const [newDeviceUid, setNewDeviceUid] = useState("");
  const [issuedApiKey, setIssuedApiKey] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    try {
      const [p, c, d] = await Promise.all([
        fetchPatientProfile(),
        fetchPatientContacts(),
        fetchMyDevices(),
      ]);
      setProfile(p);
      setBloodGroup(p.blood_group ?? "");
      setAllergies(p.allergies ?? "");
      setConditions(p.medical_conditions ?? "");
      setHomeAddress(p.home_address ?? "");
      setContacts(c);
      setDevices(d);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load profile.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleSaveProfile = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    try {
      await updatePatientProfile({
        blood_group: bloodGroup || null,
        allergies: allergies.trim() || null,
        medical_conditions: conditions.trim() || null,
        home_address: homeAddress.trim() || null,
      });
      setNotice("Medical profile updated.");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update profile.");
    }
  };

  const handleAddContact = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    if (cPhone.trim().length < 7) {
      setError("Enter a valid phone number (at least 7 characters).");
      return;
    }
    try {
      await createPatientContact({
        name: cName.trim(),
        relationship: cRel.trim(),
        phone: cPhone.trim(),
        telegram_chat_id: cTelegram.trim() || null,
        priority_order: contacts.length + 1,
      });
      setCName("");
      setCRel("");
      setCPhone("");
      setCTelegram("");
      setNotice("Emergency contact added.");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to add contact.");
    }
  };

  const handleDeleteContact = async (contactId: string) => {
    setError(null);
    try {
      await deletePatientContact(contactId);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to delete contact.");
    }
  };

  const handleRegisterDevice = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setIssuedApiKey(null);
    try {
      const res = await registerPatientDevice({ device_uid: newDeviceUid.trim() });
      setIssuedApiKey(res.device_api_key);
      setNewDeviceUid("");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to register device.");
    }
  };

  return (
    <AppShell title="Medical Profile & Contacts" subtitle={profile?.full_name ?? "Patient"} isSimulated>
      <div className="mx-auto max-w-lg space-y-4 pb-20">
        {error && (
          <div className="flex items-center gap-2 rounded-card border border-red-200 bg-[#FEE2E2] px-4 py-3 text-sm text-[#DC2626]">
            <ShieldAlert className="h-5 w-5 shrink-0" />
            <span>{error}</span>
          </div>
        )}
        {notice && (
          <div className="flex items-center gap-2 rounded-card border border-emerald-200 bg-[#D1FAE5] px-4 py-3 text-sm text-[#059669]">
            <CheckCircle2 className="h-5 w-5 shrink-0" />
            <span>{notice}</span>
          </div>
        )}

        {loading ? (
          <div className="rounded-card border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
            Loading medical profile...
          </div>
        ) : (
          <>
            <form
              onSubmit={handleSaveProfile}
              className="space-y-3 rounded-card border border-slate-200 bg-white p-4"
            >
              <h2 className="font-display text-sm font-bold text-slate-900">Medical Profile</h2>
              <div>
                <label className="block text-xs font-medium text-slate-700">Blood Group</label>
                <select
                  value={bloodGroup}
                  onChange={(e) => setBloodGroup(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                >
                  {BLOOD_GROUPS.map((bg) => (
                    <option key={bg} value={bg}>
                      {bg || "Not specified"}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700">Allergies</label>
                <input
                  type="text"
                  value={allergies}
                  onChange={(e) => setAllergies(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700">
                  Medical Conditions
                </label>
                <input
                  type="text"
                  value={conditions}
                  onChange={(e) => setConditions(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700">Home Address</label>
                <textarea
                  rows={2}
                  value={homeAddress}
                  onChange={(e) => setHomeAddress(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <button
                type="submit"
                className="w-full rounded-md bg-[#0F4C81] py-2 text-sm font-semibold text-white hover:bg-[#0A355C]"
              >
                Save Medical Profile
              </button>
            </form>

            <div className="rounded-card border border-slate-200 bg-white p-4">
              <h2 className="font-display text-sm font-bold text-slate-900">Emergency Contacts</h2>
              {contacts.length === 0 ? (
                <p className="mt-2 text-xs text-slate-500">No emergency contacts configured.</p>
              ) : (
                <ul className="mt-3 divide-y divide-slate-100">
                  {contacts.map((c) => (
                    <li key={c.id} className="flex items-center justify-between py-2.5 text-xs">
                      <div>
                        <div className="font-semibold text-slate-900">
                          {c.name} ({c.relationship})
                        </div>
                        <div className="font-mono text-slate-500">
                          {c.phone}
                          {c.telegram_chat_id ? ` • TG: ${c.telegram_chat_id}` : ""}
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => handleDeleteContact(c.id)}
                        aria-label={`Remove ${c.name}`}
                        className="rounded p-1.5 text-slate-400 hover:bg-red-50 hover:text-[#DC2626]"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </li>
                  ))}
                </ul>
              )}

              <form onSubmit={handleAddContact} className="mt-4 space-y-2 border-t border-slate-100 pt-3">
                <div className="grid grid-cols-2 gap-2">
                  <input
                    type="text"
                    required
                    value={cName}
                    onChange={(e) => setCName(e.target.value)}
                    placeholder="Contact name"
                    className="rounded-md border border-slate-300 px-2.5 py-2 text-xs"
                  />
                  <input
                    type="text"
                    required
                    value={cRel}
                    onChange={(e) => setCRel(e.target.value)}
                    placeholder="Relationship"
                    className="rounded-md border border-slate-300 px-2.5 py-2 text-xs"
                  />
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <input
                    type="text"
                    required
                    value={cPhone}
                    onChange={(e) => setCPhone(e.target.value)}
                    placeholder="+919848000002"
                    className="rounded-md border border-slate-300 px-2.5 py-2 text-xs"
                  />
                  <input
                    type="text"
                    value={cTelegram}
                    onChange={(e) => setCTelegram(e.target.value)}
                    placeholder="Telegram Chat ID (opt)"
                    className="rounded-md border border-slate-300 px-2.5 py-2 text-xs"
                  />
                </div>
                <button
                  type="submit"
                  className="inline-flex w-full items-center justify-center gap-1 rounded-md border border-[#0F4C81] py-2 text-xs font-semibold text-[#0F4C81] hover:bg-blue-50"
                >
                  <Plus className="h-3.5 w-3.5" />
                  Add Emergency Contact
                </button>
              </form>
            </div>

            <div className="rounded-card border border-slate-200 bg-white p-4">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Watch className="h-4 w-4 text-[#0F4C81]" />
                  <h2 className="font-display text-sm font-bold text-slate-900">
                    Registered Wristbands
                  </h2>
                </div>
                <SimulatedBadge label="SIMULATED" />
              </div>

              {devices.length > 0 && (
                <ul className="mt-2 space-y-1.5 text-xs">
                  {devices.map((d) => (
                    <li
                      key={d.id}
                      className="flex items-center justify-between rounded bg-slate-50 px-3 py-2"
                    >
                      <span className="font-mono font-semibold">{d.device_uid}</span>
                      <span className="font-mono text-slate-500">
                        {d.firmware_version} • {d.battery_pct ?? "—"}%
                      </span>
                    </li>
                  ))}
                </ul>
              )}

              {issuedApiKey && (
                <div className="mt-3 rounded-md border border-amber-300 bg-[#FEF3C7] p-3 text-xs">
                  <div className="font-semibold text-amber-900">
                    One-Time Device API Key (copy now):
                  </div>
                  <div className="mt-1 break-all font-mono text-slate-900">{issuedApiKey}</div>
                </div>
              )}

              <form onSubmit={handleRegisterDevice} className="mt-3 flex gap-2">
                <input
                  type="text"
                  required
                  minLength={3}
                  value={newDeviceUid}
                  onChange={(e) => setNewDeviceUid(e.target.value)}
                  placeholder="e.g. WB-GNT-SIM-002"
                  className="flex-1 rounded-md border border-slate-300 px-2.5 py-2 text-xs"
                />
                <button
                  type="submit"
                  className="rounded-md bg-[#0F4C81] px-3 py-2 text-xs font-semibold text-white hover:bg-[#0A355C]"
                >
                  Register
                </button>
              </form>
            </div>
          </>
        )}
      </div>
      <PatientNav />
    </AppShell>
  );
}
