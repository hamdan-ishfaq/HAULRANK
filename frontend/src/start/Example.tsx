import { useRef, useState } from "react";
import { money, miles } from "../lib/format";
import { Field } from "../ui/Field";
import { StatusTag } from "../ui/StatusTag";
import { useFlip } from "../ui/useFlip";
import { LOADS, MPG, PLACES, START } from "./sample";
import type { Place } from "./sample";
import { rankSample } from "./score";
import type { Scored } from "./score";

const nameOf = (r: Scored) => LOADS.find((l) => l.id === r.load.id)!.name;

// One or two plain sentences about the current order, built from its numbers.
function verdict(rows: Scored[]): string {
  const best = rows[0];
  if (best.score === null) return "None of these loads fits the driver's hours. Give the driver more hours.";
  const richest = [...rows].sort((a, b) => b.load.rate - a.load.rate)[0];
  const head = `${nameOf(best)} is the best choice: ${money(best.left)} left after fuel.`;
  if (richest === best) return `${head} Here it also pays the most.`;
  if (richest.score === null) {
    return `${head} ${nameOf(richest)} pays more, but needs ${richest.hoursNeeded.toFixed(1)} driving hours.`;
  }
  const why = richest.left < best.left ? `leaves only ${money(richest.left)}` : `earns less for each mile driven`;
  return `${head} ${nameOf(richest)} pays ${money(richest.load.rate - best.load.rate)} more, but ${why}: the truck first drives ${miles(richest.emptyMiles)} empty to collect it.`;
}

export function Example() {
  const [place, setPlace] = useState<Place>(START.place);
  const [diesel, setDiesel] = useState(START.diesel);
  const [hours, setHours] = useState(START.hours);
  const rows = rankSample({ ...PLACES[place], mpg: MPG, hours }, LOADS, diesel);
  const list = useRef<HTMLOListElement>(null);
  useFlip(list);
  const most = Math.max(...rows.map((r) => r.load.rate));

  return (
    <section className="panel example" aria-label="Try it with sample loads">
      <h2>Try it with three sample loads</h2>
      <p className="muted">Change the truck, the fuel price or the driver's hours and watch the order change.</p>
      <div className="controls">
        <Field label="The truck is in">
          <select value={place} onChange={(e) => setPlace(e.target.value as Place)}>
            {Object.keys(PLACES).map((p) => (
              <option key={p}>{p}</option>
            ))}
          </select>
        </Field>
        <Field label={`Diesel: $${diesel.toFixed(2)} a gallon`}>
          <input type="range" min="3" max="7" step="0.1" value={diesel} onChange={(e) => setDiesel(Number(e.target.value))} />
        </Field>
        <Field label={`Driver can still drive ${hours} hours today`}>
          <input type="range" min="4" max="14" step="1" value={hours} onChange={(e) => setHours(Number(e.target.value))} />
        </Field>
      </div>
      <p className="verdict" role="status">
        {verdict(rows)}
      </p>
      <ol ref={list} className="offers">
        {rows.map((r, i) => (
          <li key={r.load.id} data-key={r.load.id} className={i === 0 && r.score !== null ? "best" : undefined}>
            <div>
              <strong>{nameOf(r)}</strong>
              <span className="tags">
                {i === 0 && r.score !== null && <StatusTag tone="strong">best choice</StatusTag>}
                {r.load.rate === most && <StatusTag tone="neutral">pays most</StatusTag>}
                {r.score === null && <StatusTag tone="bad">not enough hours</StatusTag>}
              </span>
              <small>
                Collect in {LOADS.find((l) => l.id === r.load.id)!.from}: {miles(r.emptyMiles)} empty, then {miles(r.load.miles)} loaded.{" "}
                {r.hoursNeeded.toFixed(1)} driving hours.
              </small>
            </div>
            <dl className="sum">
              <div>
                <dt>Pays</dt>
                <dd>{money(r.load.rate)}</dd>
              </div>
              <div>
                <dt>Fuel</dt>
                <dd>−{money(r.fuelCost)}</dd>
              </div>
              <div className="left">
                <dt>Left</dt>
                <dd>{money(r.left)}</dd>
              </div>
            </dl>
          </li>
        ))}
      </ol>
      <small>
        Sample data, not real loads. Fuel is for all miles at {MPG} miles a gallon. The order uses the same scoring formula as
        the app: pay per mile, empty miles, fuel, hours and preferred destinations.
      </small>
    </section>
  );
}
