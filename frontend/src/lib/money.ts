import type { RankResult, Truck } from "../api/client";

const AVG_SPEED_MPH = 55;

// A ranked load in money and hours, from the same fuel formula as the backend.
export function loadMoney(row: RankResult, truck: Truck, diesel: number) {
  const pay = row.rate_usd ?? row.rate_per_mile * (row.miles ?? 0);
  const loaded = row.miles ?? (row.rate_per_mile ? pay / row.rate_per_mile : 0);
  const fuel = truck.mpg > 0 ? (diesel / truck.mpg) * (loaded + row.deadhead_miles) : 0;
  const hours = row.est_transit_hours === undefined ? undefined : row.deadhead_miles / AVG_SPEED_MPH + row.est_transit_hours;
  return { pay, fuel, left: pay - fuel, loaded, hours };
}
