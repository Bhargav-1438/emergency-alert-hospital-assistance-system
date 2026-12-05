import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  CheckCircle2,
  Compass,
  Hospital as HospitalIcon,
  MapPin,
  Navigation,
  Radio,
  ShieldAlert,
  Truck,
} from "lucide-react";
import { ApiError } from "../../shared/api/client";
import {
  fetchDriverAssignment,
  updateDriverAvailability,
  updateDriverCaseStatus,
  updateDriverLocation,
} from "../../shared/api/drivers";
import { AppShell } from "../../shared/design/AppShell";
import { SimulatedBadge } from "../../shared/design/SimulatedBadge";
import { StatusBadge } from "../../shared/design/StatusBadge";
import { EmergencyMap, type MapMarker } from "../../shared/maps/EmergencyMap";
import type { CaseStatus, DriverAssignmentResponse } from "../../shared/types/api";
import { useWebSocket } from "../../shared/ws/WebSocketProvider";

type GpsState = "idle" | "requesting" | "sharing" | "denied" | "unavailable";

const NEXT_TRANSITION: Partial<
  Record<
    CaseStatus,
    { nextStatus: Extract<CaseStatus, "EN_ROUTE" | "ARRIVED" | "AT_HOSPITAL">; label: string }
  >
> = {
  AMBULANCE_ASSIGNED: { nextStatus: "EN_ROUTE", label: "Start En Route" },
  EN_ROUTE: { nextStatus: "ARRIVED", label: "Mark Arrived at Pickup" },
  ARRIVED: { nextStatus: "AT_HOSPITAL", label: "Arrived at Hospital" },
};

export function DriverDispatchPage() {
  const { subscribe } = useWebSocket();

  const [assignment, setAssignment] = useState<DriverAssignmentResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionBusy, setActionBusy] = useState(false);

  const [gpsState, setGpsState] = useState<GpsState>("idle");
  const [gpsMessage, setGpsMessage] = useState<string | null>(null);
  const [driverCoords, setDriverCoords] = useState<{ lat: number; lng: number } | null>(null);
  const watchIdRef = useRef<number | null>(null);

  const loadAssignment = useCallback(async () => {
    try {
      const data = await fetchDriverAssignment();
      setAssignment(data);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load driver assignment.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAssignment();
  }, [loadAssignment]);

  useEffect(() => {
    return subscribe((msg) => {
      if (
        msg.event === "ws.reconnected" ||
        msg.event === "driver.dispatch_assigned" ||
        msg.event === "case.status_changed"
      ) {
        loadAssignment();
      }
    });
  }, [loadAssignment, subscribe]);

  const stopGpsSharing = useCallback(() => {
    if (watchIdRef.current !== null && "geolocation" in navigator) {
      navigator.geolocation.clearWatch(watchIdRef.current);
      watchIdRef.current = null;
    }
    setGpsState("idle");
    setGpsMessage("Live GPS sharing paused.");
  }, []);

  useEffect(() => {
    return () => {
      if (watchIdRef.current !== null && "geolocation" in navigator) {
        navigator.geolocation.clearWatch(watchIdRef.current);
      }
    };
  }, []);

  const startGpsSharing = () => {
    if (!("geolocation" in navigator)) {
      setGpsState("unavailable");
      setGpsMessage("Browser Geolocation API is not supported on this device.");
      return;
    }

    setGpsState("requesting");
    setGpsMessage("Requesting browser location permission...");

    watchIdRef.current = navigator.geolocation.watchPosition(
      async (pos) => {
        const lat = pos.coords.latitude;
        const lng = pos.coords.longitude;
        const headingDeg =
          pos.coords.heading !== null && !Number.isNaN(pos.coords.heading)
            ? pos.coords.heading
            : null;
        const speedKmh =
          pos.coords.speed !== null && !Number.isNaN(pos.coords.speed)
            ? Number((pos.coords.speed * 3.6).toFixed(1))
            : null;

        setDriverCoords({ lat, lng });
        setGpsState("sharing");
        setGpsMessage("Sharing live device GPS.");

        try {
          await updateDriverLocation({
            lat,
            lng,
            heading_deg: headingDeg,
            speed_kmh: speedKmh,
            is_simulated: false,
          });
          await loadAssignment();
        } catch (err) {
          setGpsMessage(
            err instanceof ApiError
              ? `Location upload failed: ${err.message}`
              : "Location upload failed.",
          );
        }
      },
      (geoErr) => {
        if (geoErr.code === geoErr.PERMISSION_DENIED) {
          setGpsState("denied");
          setGpsMessage("Location permission denied. Enable browser location access to share GPS.");
        } else {
          setGpsState("unavailable");
          setGpsMessage("Device GPS signal is currently unavailable.");
        }
        if (watchIdRef.current !== null) {
          navigator.geolocation.clearWatch(watchIdRef.current);
          watchIdRef.current = null;
        }
      },
      { enableHighAccuracy: true, maximumAge: 5000, timeout: 10000 },
    );
  };

  const handleToggleAvailability = async () => {
    if (!assignment || assignment.has_assignment) return;
    const target = assignment.ambulance_status === "OFFLINE" ? "AVAILABLE" : "OFFLINE";
    setActionBusy(true);
    setError(null);
    try {
      await updateDriverAvailability(target);
      await loadAssignment();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update availability.");
    } finally {
      setActionBusy(false);
    }
  };

  const handleAdvanceStatus = async () => {
    if (!assignment?.case_id || !assignment.case_status) return;
    const transition = NEXT_TRANSITION[assignment.case_status];
    if (!transition) return;

    setActionBusy(true);
    setError(null);
    try {
      await updateDriverCaseStatus(assignment.case_id, transition.nextStatus);
      await loadAssignment();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update case status.");
    } finally {
      setActionBusy(false);
    }
  };

  const mapMarkers: MapMarker[] = useMemo(() => {
    const markers: MapMarker[] = [];
    if (assignment?.pickup) {
      markers.push({
        id: "pickup",
        lat: assignment.pickup.lat,
        lng: assignment.pickup.lng,
        label: `Patient Pickup (${assignment.case_code ?? "Case"})`,
        color: "red",
      });
    }
    if (assignment?.hospital_location) {
      markers.push({
        id: "hospital",
        lat: assignment.hospital_location.lat,
        lng: assignment.hospital_location.lng,
        label: assignment.hospital_name ?? "Destination Hospital",
        color: "navy",
      });
    }
    if (driverCoords) {
      markers.push({
        id: "driver",
        lat: driverCoords.lat,
        lng: driverCoords.lng,
        label: `${assignment?.vehicle_number ?? "Ambulance"} (Your GPS)`,
        color: "green",
      });
    }
    return markers;
  }, [assignment, driverCoords]);

  const nextTransition = assignment?.case_status
    ? NEXT_TRANSITION[assignment.case_status]
    : undefined;

  const etaMinutes = assignment?.route
    ? Math.max(1, Math.round(assignment.route.duration_seconds / 60))
    : null;

  return (
    <AppShell
      title={assignment ? `Unit ${assignment.vehicle_number}` : "Driver Dispatch PWA"}
      subtitle="Ambulance Navigation & Field Status"
      isSimulated={assignment?.ambulance_is_simulated ?? true}
    >
      <div className="mx-auto max-w-lg space-y-4 pb-8">
        {error && (
          <div className="flex items-center gap-2 rounded-card border border-red-200 bg-[#FEE2E2] px-4 py-3 text-sm text-[#DC2626]">
            <ShieldAlert className="h-5 w-5 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {loading ? (
          <div className="rounded-card border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
            Loading ambulance assignment...
          </div>
        ) : !assignment ? (
          <div className="rounded-card border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
            No ambulance record linked to this driver account.
          </div>
        ) : (
          <>
            {/* Top Status & Controls Card */}
            <div className="rounded-card border border-slate-200 bg-white p-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2.5">
                  <Truck className="h-5 w-5 text-[#0F4C81]" />
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-sm font-bold text-slate-900">
                        {assignment.vehicle_number}
                      </span>
                      {assignment.ambulance_is_simulated && <SimulatedBadge />}
                    </div>
                    <p className="font-mono text-xs text-slate-500">
                      Status: {assignment.ambulance_status}
                    </p>
                  </div>
                </div>

                <button
                  type="button"
                  disabled={actionBusy || assignment.has_assignment}
                  onClick={handleToggleAvailability}
                  title={
                    assignment.has_assignment
                      ? "Cannot go offline while assigned to an active case"
                      : "Toggle availability"
                  }
                  className={`min-h-[40px] rounded-md px-3 py-1.5 text-xs font-semibold transition disabled:opacity-50 ${
                    assignment.ambulance_status === "OFFLINE"
                      ? "bg-[#059669] text-white hover:bg-emerald-700"
                      : "border border-slate-300 bg-slate-50 text-slate-700 hover:bg-slate-100"
                  }`}
                >
                  {assignment.has_assignment
                    ? "On Active Assignment"
                    : assignment.ambulance_status === "OFFLINE"
                      ? "Go Available"
                      : "Go Offline"}
                </button>
              </div>

              {/* Explicit Browser GPS Sharing Controls */}
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3">
                <div className="flex items-center gap-2 text-xs text-slate-600">
                  <Radio
                    className={`h-4 w-4 ${
                      gpsState === "sharing" ? "text-[#059669]" : "text-slate-400"
                    }`}
                  />
                  <span>{gpsMessage ?? "Device GPS sharing is off."}</span>
                </div>
                {gpsState === "sharing" ? (
                  <button
                    type="button"
                    onClick={stopGpsSharing}
                    className="rounded-md border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                  >
                    Stop GPS
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={startGpsSharing}
                    disabled={gpsState === "requesting"}
                    className="rounded-md bg-[#0F4C81] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#0A355C] disabled:opacity-60"
                  >
                    {gpsState === "requesting" ? "Requesting..." : "Share Live GPS"}
                  </button>
                )}
              </div>
            </div>

            {/* Active Dispatch vs Standby */}
            {!assignment.has_assignment ? (
              <div className="rounded-card border border-slate-200 bg-white p-8 text-center">
                <CheckCircle2 className="mx-auto h-10 w-10 text-[#059669]" />
                <h2 className="mt-3 font-display text-base font-bold text-slate-900">
                  {assignment.ambulance_status === "OFFLINE"
                    ? "Unit Offline"
                    : "Standby — Ready for Dispatch"}
                </h2>
                <p className="mt-1 text-sm text-slate-500">
                  New hospital-accepted emergency dispatches will appear here automatically.
                </p>
              </div>
            ) : (
              <>
                {/* Route Map & ETA */}
                <div className="rounded-card border border-slate-200 bg-white p-4">
                  <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-sm font-bold text-[#0F4C81]">
                        {assignment.case_code}
                      </span>
                      {assignment.case_status && <StatusBadge status={assignment.case_status} />}
                    </div>

                    {assignment.route && etaMinutes !== null && (
                      <div className="flex items-center gap-1.5">
                        <span className="inline-flex items-center gap-1 rounded bg-blue-50 px-2 py-0.5 font-mono text-xs font-bold text-[#0F4C81] tabular-nums">
                          <Compass className="h-3.5 w-3.5" />
                          ETA {etaMinutes} min • {(assignment.route.distance_meters / 1000).toFixed(1)}{" "}
                          km
                        </span>
                        {assignment.route.is_simulated_eta ? (
                          <SimulatedBadge label="HAVERSINE EST." />
                        ) : (
                          <span className="rounded border border-emerald-200 bg-[#D1FAE5] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[#059669]">
                            OSRM
                          </span>
                        )}
                      </div>
                    )}
                  </div>

                  <EmergencyMap
                    markers={mapMarkers}
                    routeGeoJson={assignment.route?.geometry_geojson ?? null}
                    heightClass="h-64"
                  />

                  <div className="mt-3 grid gap-2 text-xs text-slate-700 sm:grid-cols-2">
                    {assignment.pickup && (
                      <div className="flex items-start gap-2 rounded-md bg-slate-50 p-2.5">
                        <MapPin className="mt-0.5 h-4 w-4 shrink-0 text-[#DC2626]" />
                        <div>
                          <div className="font-semibold text-slate-900">Pickup Coordinates</div>
                          <div className="font-mono tabular-nums">
                            {assignment.pickup.lat.toFixed(5)}, {assignment.pickup.lng.toFixed(5)}
                          </div>
                        </div>
                      </div>
                    )}
                    {assignment.hospital_location && (
                      <div className="flex items-start gap-2 rounded-md bg-slate-50 p-2.5">
                        <HospitalIcon className="mt-0.5 h-4 w-4 shrink-0 text-[#0F4C81]" />
                        <div>
                          <div className="flex items-center gap-1.5 font-semibold text-slate-900">
                            <span>{assignment.hospital_name ?? "Hospital"}</span>
                            {assignment.hospital_location.is_simulated && <SimulatedBadge />}
                          </div>
                          <div className="font-mono tabular-nums">
                            {assignment.hospital_location.lat.toFixed(5)},{" "}
                            {assignment.hospital_location.lng.toFixed(5)}
                          </div>
                        </div>
                      </div>
                    )}
                  </div>
                </div>

                {/* Glove-Friendly Primary Status Action */}
                {nextTransition && (
                  <button
                    type="button"
                    disabled={actionBusy}
                    onClick={handleAdvanceStatus}
                    className="flex min-h-[56px] w-full items-center justify-center gap-2 rounded-card bg-[#0F4C81] px-6 py-4 text-base font-bold text-white shadow-sm hover:bg-[#0A355C] disabled:opacity-60"
                  >
                    <Navigation className="h-5 w-5" />
                    {actionBusy ? "Updating..." : nextTransition.label}
                  </button>
                )}
              </>
            )}
          </>
        )}
      </div>
    </AppShell>
  );
}
