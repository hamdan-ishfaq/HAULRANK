// The backend's scoring formula, for the example on the start page, which runs
// before sign-in. It mirrors rank_loads in backend/apps/scoring/engine.py;
// score.test.ts and test_sample_parity.py check both against the same fixtures.
import { WEIGHTS } from "../lib/score.ts";

const AVG_SPEED_MPH = 55;
const EARTH_RADIUS_MI = 3958.8;

export type SampleTruck = {
  lat: number;
  lon: number;
  mpg: number;
  hours: number;
  preferred?: string[];
  noGo?: string[];
};

export type SampleLoad = {
  id: number;
  originLat: number;
  originLon: number;
  market: string;
  miles: number;
  rate: number;
  transitHours: number;
};

export type Scored = {
  load: SampleLoad;
  emptyMiles: number;
  fuelCost: number;
  left: number;
  hoursNeeded: number;
  /** null when the driver does not have the hours: the load is not ranked. */
  score: number | null;
};

export function haversineMiles(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const rad = (d: number) => (d * Math.PI) / 180;
  const a =
    Math.sin((rad(lat2) - rad(lat1)) / 2) ** 2 +
    Math.cos(rad(lat1)) * Math.cos(rad(lat2)) * Math.sin((rad(lon2) - rad(lon1)) / 2) ** 2;
  return 2 * EARTH_RADIUS_MI * Math.asin(Math.sqrt(a));
}

function minmax(values: number[]): number[] {
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  return values.map((v) => (hi === lo ? 1 : (v - lo) / (hi - lo)));
}

// Best first; loads that do not fit the driver's hours come last, unscored.
export function rankSample(truck: SampleTruck, loads: SampleLoad[], diesel: number): Scored[] {
  const fuelPerMile = truck.mpg > 0 ? diesel / truck.mpg : 0;
  const all: Scored[] = loads.map((load) => {
    const emptyMiles = haversineMiles(truck.lat, truck.lon, load.originLat, load.originLon);
    const fuelCost = fuelPerMile * (load.miles + emptyMiles);
    const hoursNeeded = emptyMiles / AVG_SPEED_MPH + load.transitHours;
    return { load, emptyMiles, fuelCost, left: load.rate - fuelCost, hoursNeeded, score: null };
  });
  const fit = all.filter((r) => r.hoursNeeded <= truck.hours);
  if (fit.length) {
    const pay = minmax(fit.map((r) => r.load.rate / r.load.miles));
    const empty = minmax(fit.map((r) => r.emptyMiles));
    const fuel = minmax(fit.map((r) => r.left / r.load.miles));
    const market = minmax(
      fit.map((r) =>
        truck.noGo?.includes(r.load.market) ? 0 : truck.preferred?.includes(r.load.market) ? 1 : 0.5,
      ),
    );
    fit.forEach((r, i) => {
      r.score =
        WEIGHTS.rate * pay[i] +
        WEIGHTS.deadhead * (1 - empty[i]) +
        WEIGHTS.fuel * fuel[i] +
        WEIGHTS.hos +
        WEIGHTS.market * market[i];
    });
  }
  return all.sort((a, b) => (b.score ?? -1) - (a.score ?? -1) || a.load.id - b.load.id);
}
