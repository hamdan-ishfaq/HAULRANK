// City names for coordinates. Covers the cities the demo data uses; anything
// else is shown as coordinates. No geocoding service is called.
const CITIES: [string, number, number][] = [
  ["Dallas, TX", 32.7767, -96.797],
  ["Houston, TX", 29.7604, -95.3698],
  ["Oklahoma City, OK", 35.4676, -97.5164],
  ["Austin, TX", 30.2672, -97.7431],
  ["Memphis, TN", 35.1495, -90.049],
  ["Atlanta, GA", 33.749, -84.388],
  ["Chicago, IL", 41.8781, -87.6298],
  ["Phoenix, AZ", 33.4484, -112.074],
];

export function place(lat: number, lon: number): string {
  const hit = CITIES.find(([, a, b]) => Math.abs(a - lat) < 0.3 && Math.abs(b - lon) < 0.3);
  return hit ? hit[0] : `${lat.toFixed(1)}, ${lon.toFixed(1)}`;
}

export const route = (l: {
  origin_lat: number;
  origin_lon: number;
  dest_lat: number;
  dest_lon: number;
}) => `${place(l.origin_lat, l.origin_lon)} to ${place(l.dest_lat, l.dest_lon)}`;
