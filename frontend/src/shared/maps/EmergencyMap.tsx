import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";

export interface MapMarker {
  id: string;
  lat: number;
  lng: number;
  label: string;
  color?: "red" | "navy" | "amber" | "green";
}

const COLOR_HEX: Record<NonNullable<MapMarker["color"]>, string> = {
  red: "#DC2626",
  navy: "#0F4C81",
  amber: "#D97706",
  green: "#059669",
};

export function EmergencyMap({
  markers,
  routeGeoJson,
  heightClass = "h-72",
}: {
  markers: MapMarker[];
  routeGeoJson?: { type: string; coordinates: number[][] } | null;
  heightClass?: string;
}) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerGroupRef = useRef<L.LayerGroup | null>(null);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current).setView([16.3067, 80.4365], 13);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 19,
    }).addTo(map);

    const group = L.layerGroup().addTo(map);
    mapRef.current = map;
    layerGroupRef.current = group;

    return () => {
      map.remove();
      mapRef.current = null;
      layerGroupRef.current = null;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    const group = layerGroupRef.current;
    if (!map || !group) return;

    group.clearLayers();
    const bounds: [number, number][] = [];

    markers.forEach((m) => {
      const color = COLOR_HEX[m.color ?? "navy"];
      L.circleMarker([m.lat, m.lng], {
        radius: 9,
        color: "#ffffff",
        weight: 2,
        fillColor: color,
        fillOpacity: 0.95,
      })
        .bindPopup(`<strong>${m.label}</strong>`)
        .addTo(group);
      bounds.push([m.lat, m.lng]);
    });

    if (routeGeoJson && routeGeoJson.coordinates.length >= 2) {
      const latLngs = routeGeoJson.coordinates.map(([lng, lat]) => [lat, lng] as [number, number]);
      L.polyline(latLngs, { color: "#0F4C81", weight: 4, opacity: 0.85 }).addTo(group);
      latLngs.forEach((pt) => bounds.push(pt));
    }

    if (bounds.length === 1) {
      map.setView(bounds[0], 14);
    } else if (bounds.length > 1) {
      map.fitBounds(bounds, { padding: [32, 32] });
    }
  }, [markers, routeGeoJson]);

  const hasSimulatedHospital = markers.some(
    (m) => m.id === "hospital" && m.label.toLowerCase().includes("simulated"),
  );
  const hasAmbulance = markers.some((m) => m.id === "ambulance");

  return (
    <div className="space-y-1.5">
      <div
        ref={containerRef}
        className={`w-full overflow-hidden rounded-card border border-slate-200 ${heightClass}`}
      />
      <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-600">
        <span className="inline-flex items-center gap-1.5">
          <span className="inline-block h-2.5 w-2.5 rounded-full bg-[#DC2626]" />
          Patient / Incident
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="inline-block h-2.5 w-2.5 rounded-full bg-[#0F4C81]" />
          {hasSimulatedHospital ? "Hospital (Simulated)" : "Hospital"}
        </span>
        {hasAmbulance && (
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-2.5 w-2.5 rounded-full bg-[#D97706]" />
            Ambulance
          </span>
        )}
      </div>
    </div>
  );
}
