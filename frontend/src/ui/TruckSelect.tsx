import type { Truck } from "../api/client";
import { truckLabel } from "../lib/selection";
import { Field } from "./Field";

export function TruckSelect({ trucks, value, onChange }: { trucks: Truck[]; value: number; onChange: (id: number) => void }) {
  return (
    <Field label="Truck" className="grow">
      <select value={value} onChange={(e) => onChange(Number(e.target.value))}>
        {trucks.map((t) => (
          <option key={t.id} value={t.id}>
            {truckLabel(t)}
          </option>
        ))}
      </select>
    </Field>
  );
}
