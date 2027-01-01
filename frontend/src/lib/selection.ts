import { useOutletContext } from "react-router-dom";
import { useTrucks } from "../api/queries";
import type { Truck } from "../api/client";
import { capital } from "./format";
import { place } from "./places";

// What the dispatcher picked. Held by the shell so it survives page changes.
export type Selection = {
  truckId: number | undefined;
  setTruckId: (id: number) => void;
  ranked: number[];
  markRanked: (id: number) => void;
};

export function useSelectedTruck() {
  const selection = useOutletContext<Selection>();
  const trucks = useTrucks();
  const truck: Truck | undefined =
    trucks.data?.find((t) => t.id === selection.truckId) ?? trucks.data?.[0];
  return { ...selection, trucks, truck };
}

export const truckLabel = (t: Truck) =>
  `Truck #${t.id} · ${capital(t.equipment_type)} · ${place(t.current_lat, t.current_lon)}`;
