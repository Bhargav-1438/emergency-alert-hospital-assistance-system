import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertOctagon,
  Battery,
  CheckCircle2,
  MapPin,
  ShieldAlert,
  Truck,
  Watch,
  XCircle,
} from "lucide-react";
import { cancelCaseAsFalseAlarm } from "../../shared/api/cases";
import { ApiError } from "../../shared/api/client";
import {
  fetchMyDevices,
  fetchPatientCases,
  fetchPatientProfile,
  reportPatientLocation,
  submitManualSos,
} from "../../shared/api/patients";
import { AppShell } from "../../shared/design/AppShell";
import { SimulatedBadge } from "../../shared/design/SimulatedBadge";
import { StatusBadge } from "../../shared/design/StatusBadge";
import { EmergencyMap, type MapMarker } from "../../shared/maps/EmergencyMap";
import type {
  CaseDetailResponse,
  DeviceSummaryResponse,
  PatientProfileResponse,
} from "../../shared/types/api";
import { useWebSocket } from "../../shared/ws/WebSocketProvider";
import { PatientNav } from "./PatientNav";
import { WristbandSimulatorCard } from "./WristbandSimulatorCard";

const TERMINAL_STATUSES = new Set(["CLOSED", "FALSE_ALARM"]);

export function PatientHomePage() {
  const { subscribe } = useWebSocket();

  const [profile, setProfile] = useState<PatientProfileResponse | null>(null);
  const [devices, setDevices] = useState<DeviceSummaryResponse[]>([]);
  const [activeCase, setActiveCase] = useState<CaseDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [sosSuccess, setSosSuccess] = useState<string | null>(null);
  const [sosNotes, setSosNotes] = useState("");
  const [sosBusy, setSosBusy] = useState(false);

  const [gpsStatus, setGpsStatus] = useState<string>("Location not yet shared this session.");
  const [currentCoords, setCurrentCoords] = useState<{ lat: number; lng: number } | null>(null);
  const pendingEventIdRef = useRef<string | null>(null);
  const autoGpsAttemptedRef = useRef<boolean>(false);

  const loadData = useCallback(async () => {
    try {
      const [prof, devs, cases] = await Promise.all([
        fetchPatientProfile(),
        fetchMyDevices(),
        fetchPatientCases(),
      ]);
      setProfile(prof);
      setDevices(devs);
      const currentActive = cases.find((c) => !TERMINAL_STATUSES.has(c.status)) ?? null;
      setActiveCase(currentActive);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load patient dashboard.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  useEffect(() => {
    if (autoGpsAttemptedRef.current) return;
    autoGpsAttemptedRef.current = true;
    if (!("geolocation" in navigator)) return;

    const tryAutoSync = () => {
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          const coords = {
            lat: pos.coords.latitude,
            lng: pos.coords.longitude,
            accuracy: pos.coords.accuracy,
          };
          setCurrentCoords({ lat: coords.lat, lng: coords.lng });
          setGpsStatus(`GPS acquired (±${Math.round(coords.accuracy)}m) and synced.`);
          void reportPatientLocation({
            lat: coords.lat,
            lng: coords.lng,
            accuracy_m: coords.accuracy,
          }).catch(() => undefined);
        },
        (geoErr) => {
          if (geoErr.code === geoErr.PERMISSION_DENIED) {
            setGpsStatus("Location permission denied. Fallback address will be used if set.");
          }
        },
        { enableHighAccuracy: true, timeout: 6000, maximumAge: 30000 },
      );
    };

    if ("permissions" in navigator && typeof navigator.permissions.query === "function") {
      navigator.permissions
        .query({ name: "geolocation" })
        .then((perm) => {
          if (perm.state === "denied") {
            setGpsStatus("Location permission denied. Fallback address will be used if set.");
            return;
          }
          tryAutoSync();
        })
        .catch(() => {
          tryAutoSync();
        });
    } else {
      tryAutoSync();
    }
  }, []);

  useEffect(() => {
    return subscribe((msg) => {
      if (
        msg.event === "ws.reconnected" ||
        msg.event === "case.status_changed" ||
        msg.event === "ambulance.location_updated"
      ) {
        loadData();
      }
    });
  }, [loadData, subscribe]);

  const requestCurrentPosition = (): Promise<{ lat: number; lng: number; accuracy: number } | null> => {
    return new Promise((resolve) => {
      if (!("geolocation" in navigator)) {
        setGpsStatus("Browser Geolocation is not supported on this device.");
        resolve(null);
        return;
      }
      setGpsStatus("Requesting browser location permission...");
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          const coords = {
            lat: pos.coords.latitude,
            lng: pos.coords.longitude,
            accuracy: pos.coords.accuracy,
          };
          setCurrentCoords({ lat: coords.lat, lng: coords.lng });
          setGpsStatus(`GPS acquired (±${Math.round(coords.accuracy)}m).`);
          resolve(coords);
        },
        (geoErr) => {
          if (geoErr.code === geoErr.PERMISSION_DENIED) {
            setGpsStatus("Location permission denied. Fallback address will be used if set.");
          } else {
            setGpsStatus("Current GPS unavailable. Fallback location will be used if available.");
          }
          resolve(null);
        },
        { enableHighAccuracy: true, timeout: 6000, maximumAge: 10000 },
      );
    });
  };

  const handleShareLocation = async () => {
    setError(null);
    const coords = await requestCurrentPosition();
    if (!coords) return;
    try {
      await reportPatientLocation({
        lat: coords.lat,
        lng: coords.lng,
        accuracy_m: coords.accuracy,
      });
      setGpsStatus("Current location synced with CSP backend.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to sync location.");
    }
  };

  const handleManualSos = async () => {
    if (sosBusy) return;
    setSosBusy(true);
    setError(null);
    setSosSuccess(null);

    if (!pendingEventIdRef.current) {
      const uid =
        typeof crypto !== "undefined" && "randomUUID" in crypto
          ? crypto.randomUUID()
          : `${Date.now()}_${Math.random().toString(16).slice(2)}`;
      pendingEventIdRef.current = `sos_${uid}`;
    }

    try {
      const coords = currentCoords
        ? { lat: currentCoords.lat, lng: currentCoords.lng }
        : await requestCurrentPosition();

      const ack = await submitManualSos({
        event_id: pendingEventIdRef.current,
        lat: coords?.lat ?? null,
        lng: coords?.lng ?? null,
        notes: sosNotes.trim() || null,
      });

      if (ack.ack_status === "ACKNOWLEDGED") {
        pendingEventIdRef.current = null;
        setSosNotes("");
        setSosSuccess(`SOS confirmed (${ack.case_code} — ${ack.case_status}).`);
        await loadData();
      }
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Unable to dispatch SOS. Please check your connection or set a home address.",
      );
    } finally {
      setSosBusy(false);
    }
  };

  const handleCancelCase = async () => {
    if (!activeCase) return;
    setError(null);
    try {
      await cancelCaseAsFalseAlarm(activeCase.id);
      setSosSuccess(null);
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to cancel emergency case.");
    }
  };

  const mapMarkers: MapMarker[] = useMemo(() => {
    if (!activeCase) return [];
    const list: MapMarker[] = [
      {
        id: "incident",
        lat: activeCase.incident_lat,
        lng: activeCase.incident_lng,
        label: `Your Incident (${activeCase.location_source})`,
        color: "red",
      },
    ];
    if (activeCase.hospital) {
      const hospLabel =
        activeCase.hospital.is_simulated &&
        !activeCase.hospital.name.toLowerCase().includes("simulated")
          ? `${activeCase.hospital.name} (Simulated)`
          : activeCase.hospital.name;
      list.push({
        id: "hospital",
        lat: activeCase.hospital.lat,
        lng: activeCase.hospital.lng,
        label: hospLabel,
        color: "navy",
      });
    }
    if (
      activeCase.ambulance &&
      activeCase.ambulance.current_lat !== null &&
      activeCase.ambulance.current_lng !== null
    ) {
      list.push({
        id: "ambulance",
        lat: activeCase.ambulance.current_lat,
        lng: activeCase.ambulance.current_lng,
        label: `${activeCase.ambulance.vehicle_number} (${activeCase.ambulance.status})`,
        color: "amber",
      });
    }
    return list;
  }, [activeCase]);

  const canCancel =
    activeCase !== null &&
    !["ARRIVED", "AT_HOSPITAL", "CLOSED", "FALSE_ALARM"].includes(activeCase.status);

  return (
    <AppShell
      title="CSP Emergency"
      subtitle={profile ? `${profile.full_name} • Patient Portal` : "Patient & Family PWA"}
      isSimulated
    >
      <div className="mx-auto max-w-lg space-y-4 pb-20">
        {error && (
          <div className="flex items-center gap-2 rounded-card border border-red-200 bg-[#FEE2E2] px-4 py-3 text-sm text-[#DC2626]">
            <ShieldAlert className="h-5 w-5 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {sosSuccess && (
          <div className="flex items-center gap-2 rounded-card border border-emerald-200 bg-[#D1FAE5] px-4 py-3 text-sm font-medium text-[#059669]">
            <CheckCircle2 className="h-5 w-5 shrink-0" />
            <span>{sosSuccess}</span>
          </div>
        )}

        {loading ? (
          <div className="rounded-card border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
            Loading patient status...
          </div>
        ) : (
          <>
            {/* Active Case vs All Clear Banner */}
            {activeCase ? (
              <div className="rounded-card border border-amber-300 bg-white p-4 shadow-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-mono text-sm font-bold text-[#0F4C81]">
                    {activeCase.case_code}
                  </span>
                  <StatusBadge status={activeCase.status} />
                </div>

                {activeCase.hospital && (
                  <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-slate-700">
                    <span className="font-semibold">{activeCase.hospital.name}</span>
                    {activeCase.hospital.is_simulated && <SimulatedBadge />}
                  </div>
                )}

                {activeCase.ambulance && (
                  <div className="mt-2 flex flex-wrap items-center gap-2 rounded-md bg-slate-50 px-3 py-2 text-xs text-slate-700">
                    <Truck className="h-4 w-4 text-[#0F4C81]" />
                    <span className="font-mono font-semibold">
                      {activeCase.ambulance.vehicle_number}
                    </span>
                    <span>({activeCase.ambulance.status})</span>
                    {activeCase.ambulance.is_simulated && <SimulatedBadge />}
                  </div>
                )}

                <div className="mt-3">
                  <EmergencyMap markers={mapMarkers} heightClass="h-56" />
                </div>

                <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                  <Link
                    to="/patient/history"
                    className="text-xs font-semibold text-[#0F4C81] hover:underline"
                  >
                    View Live Timeline &amp; Expenses →
                  </Link>
                  {canCancel && (
                    <button
                      type="button"
                      onClick={handleCancelCase}
                      className="inline-flex items-center gap-1 rounded-md border border-[#DC2626] px-3 py-1.5 text-xs font-semibold text-[#DC2626] hover:bg-red-50"
                    >
                      <XCircle className="h-3.5 w-3.5" />
                      Cancel (False Alarm)
                    </button>
                  )}
                </div>
              </div>
            ) : (
              <div className="rounded-card border border-emerald-200 bg-[#D1FAE5]/60 p-4">
                <div className="flex items-center gap-3">
                  <CheckCircle2 className="h-6 w-6 text-[#059669]" />
                  <div>
                    <h2 className="font-display text-base font-bold text-slate-900">
                      All Clear — Monitoring Active
                    </h2>
                    <p className="text-xs text-slate-700">
                      Blood Group: {profile?.blood_group ?? "Not set"} • No active emergency case.
                    </p>
                  </div>
                </div>
              </div>
            )}

            {/* Location Sync Card */}
            <div className="rounded-card border border-slate-200 bg-white p-4">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-xs text-slate-700">
                  <MapPin className="h-4 w-4 shrink-0 text-[#0F4C81]" />
                  <span>{gpsStatus}</span>
                </div>
                <button
                  type="button"
                  onClick={handleShareLocation}
                  className="shrink-0 rounded-md border border-[#0F4C81] px-3 py-1.5 text-xs font-semibold text-[#0F4C81] hover:bg-blue-50"
                >
                  Sync GPS
                </button>
              </div>
            </div>

            {/* Bound Wristband Card */}
            <div className="rounded-card border border-slate-200 bg-white p-4">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Watch className="h-4 w-4 text-[#0F4C81]" />
                  <span className="font-display text-sm font-bold text-slate-900">
                    Registered Wristbands
                  </span>
                </div>
                <SimulatedBadge label="SIMULATED HARDWARE" />
              </div>
              {devices.length === 0 ? (
                <p className="mt-2 text-xs text-slate-500">
                  No wristbands bound.{" "}
                  <Link to="/patient/profile" className="font-semibold text-[#0F4C81] underline">
                    Register in Profile
                  </Link>
                </p>
              ) : (
                <div className="mt-2 space-y-2">
                  {devices.map((dev) => (
                    <div
                      key={dev.id}
                      className="flex items-center justify-between rounded-md bg-slate-50 px-3 py-2 text-xs"
                    >
                      <div>
                        <span className="font-mono font-semibold text-slate-900">
                          {dev.device_uid}
                        </span>
                        <span className="ml-2 text-slate-500">({dev.firmware_version})</span>
                      </div>
                      <span className="inline-flex items-center gap-1 font-mono text-slate-700">
                        <Battery className="h-3.5 w-3.5 text-[#059669]" />
                        {dev.battery_pct !== null ? `${dev.battery_pct}%` : "—"}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Interactive Wristband Simulation */}
            <WristbandSimulatorCard
              devices={devices}
              hasActiveCase={activeCase !== null}
              currentCoords={currentCoords}
              onAlertAcknowledged={loadData}
            />

            {/* Manual SOS Card */}
            {!activeCase && (
              <div className="rounded-card border border-red-200 bg-white p-5">
                <label className="block text-xs font-medium text-slate-700">
                  Optional Emergency Notes
                </label>
                <input
                  type="text"
                  value={sosNotes}
                  onChange={(e) => setSosNotes(e.target.value)}
                  placeholder="e.g. Severe chest pain, road accident..."
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-[#DC2626] focus:outline-none"
                />
                <button
                  type="button"
                  disabled={sosBusy}
                  onClick={handleManualSos}
                  className="mt-3 flex min-h-[60px] w-full items-center justify-center gap-2 rounded-card bg-[#DC2626] px-6 py-4 text-base font-bold text-white shadow-sm hover:bg-red-700 disabled:opacity-60"
                >
                  <AlertOctagon className="h-6 w-6" />
                  {sosBusy ? "Dispatching SOS..." : "MANUAL SOS — REQUEST DISPATCH"}
                </button>
                <p className="mt-2 text-center text-[11px] text-slate-500">
                  Requests browser GPS before submitting. Duplicate retries are prevented.
                </p>
              </div>
            )}
          </>
        )}
      </div>
      <PatientNav />
    </AppShell>
  );
}
