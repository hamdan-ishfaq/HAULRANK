import "leaflet/dist/leaflet.css";
import L from "leaflet";
import { useEffect, useRef } from "react";
import type { TrackedTruck } from "../api/client";
import { isStale } from "./tracking";

// Loaded lazily by TrackingPanel, so Leaflet stays out of the main bundle.
// If the tiles fail, the map is blank but the list beside it still works.
export default function TruckMap({ trucks, now }: { trucks: TrackedTruck[]; now: number }) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const layer = useRef<L.LayerGroup | null>(null);

  useEffect(() => {
    if (!el.current) return;
    const m = L.map(el.current, { attributionControl: true }).setView([39.5, -98.35], 4);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 18,
      attribution:
        '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(m);
    layer.current = L.layerGroup().addTo(m);
    map.current = m;
    return () => {
      m.remove();
      map.current = null;
      layer.current = null;
    };
  }, []);

  useEffect(() => {
    const group = layer.current;
    if (!group || !map.current) return;
    group.clearLayers();
    const points: L.LatLngTuple[] = [];
    for (const t of trucks) {
      if (!t.position) continue;
      const { latitude, longitude, recorded_at, simulated, age_seconds } = t.position;
      const stale = isStale(recorded_at, now);
      const label = `Truck #${t.truck} · ${stale ? `last seen ${Math.floor(age_seconds / 60)} min ago` : "live"}${simulated ? " · simulated" : ""}`;
      L.circleMarker([latitude, longitude], {
        radius: 8,
        color: stale ? "#6b6b6b" : "#1b4d3e",
        fillColor: stale ? "#b5b5b5" : "#2e7d5b",
        fillOpacity: 0.9,
        dashArray: simulated ? "4 3" : undefined,
      })
        .bindTooltip(label)
        .addTo(group);
      points.push([latitude, longitude]);
    }
    if (points.length) map.current.fitBounds(points, { padding: [30, 30], maxZoom: 9 });
  }, [trucks, now]);

  return <div ref={el} style={{ height: 360, width: "100%", borderRadius: 4 }} aria-label="Truck map" />;
}
