// Made-up loads for the start page. Chosen so that the biggest pay cheque is
// not the best load from where the truck starts.
import type { SampleLoad } from "./score";

export const PLACES = {
  Dallas: { lat: 32.7767, lon: -96.797 },
  "Oklahoma City": { lat: 35.4676, lon: -97.5164 },
  Austin: { lat: 30.2672, lon: -97.7431 },
};
export type Place = keyof typeof PLACES;

const load = (id: number, from: Place, miles: number, rate: number): SampleLoad & { from: Place } => ({
  id,
  from,
  originLat: PLACES[from].lat,
  originLon: PLACES[from].lon,
  market: "sample",
  miles,
  rate,
  transitHours: Math.round((miles / 55) * 10) / 10,
});

export const LOADS = [
  { ...load(1, "Oklahoma City", 450, 1450), name: "Load A" },
  { ...load(2, "Dallas", 350, 1350), name: "Load B" },
  { ...load(3, "Austin", 240, 450), name: "Load C" },
];

export const MPG = 6.5;
export const START = { place: "Dallas" as Place, diesel: 3.8, hours: 14 };
