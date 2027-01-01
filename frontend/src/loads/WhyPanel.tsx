import { useQuery } from "@tanstack/react-query";
import { forwardRef, useState } from "react";
import type { ReactNode } from "react";
import { api } from "../api/client";
import type { RankResult, Truck } from "../api/client";
import { explainKey } from "../api/queries";
import { miles, money, perMile } from "../lib/format";
import { loadMoney } from "../lib/money";
import { route } from "../lib/places";
import { plain } from "../lib/plain";
import { scoreParts } from "../lib/score";
import type { ScorePart } from "../lib/score";
import { completeStep } from "../guide/steps";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import { ErrorState, Skeleton } from "../ui/States";
import { ScoreBar } from "./ScoreBar";

// One sentence about one part of the score, with this load's own numbers.
function sentence(key: ScorePart["key"], row: RankResult, truck: Truck, diesel: number): string {
  const m = loadMoney(row, truck, diesel);
  const market = row.dest_market ?? "the destination";
  switch (key) {
    case "rate":
      return `It pays ${money(m.pay)} for ${miles(m.loaded)} with cargo, which is ${perMile(row.rate_per_mile)} a mile.`;
    case "deadhead":
      return row.deadhead_miles < 1
        ? "The truck is already at the pickup, so it drives no miles empty."
        : `The truck drives ${miles(row.deadhead_miles)} with no cargo to reach the pickup.`;
    case "fuel":
      return `Diesel for ${miles(m.loaded + row.deadhead_miles)} costs about ${money(m.fuel)}, leaving ${money(m.left)} of ${money(m.pay)}.`;
    case "hos":
      return `It needs ${m.hours === undefined ? "no more than" : `about ${m.hours.toFixed(1)} of`} the ${truck.driver?.hos_hours_remaining ?? "?"} hours the driver may still drive.`;
    case "market":
      if (truck.driver?.preferred_markets.includes(market)) return `It ends in ${market}, where this driver likes to go.`;
      if (truck.driver?.no_go_markets.includes(market)) return `It ends in ${market}, which this driver avoids.`;
      return `It ends in ${market}, which this driver neither prefers nor avoids.`;
  }
}

function Compare({ a, b, truck, diesel }: { a: RankResult; b: RankResult; truck: Truck; diesel: number }) {
  const x = loadMoney(a, truck, diesel);
  const y = loadMoney(b, truck, diesel);
  const lines: [string, string, string][] = [
    ["Pays", money(x.pay), money(y.pay)],
    ["Fuel", `−${money(x.fuel)}`, `−${money(y.fuel)}`],
    ["Left after fuel", money(x.left), money(y.left)],
    ["Empty miles", miles(a.deadhead_miles), miles(b.deadhead_miles)],
    ["Driving hours", x.hours?.toFixed(1) ?? "?", y.hours?.toFixed(1) ?? "?"],
    ["Score", (a.overall * 100).toFixed(1), (b.overall * 100).toFixed(1)],
  ];
  const gap = x.left - y.left;
  const perHour = x.hours && y.hours ? ` Per driving hour that is ${money(x.left / x.hours)} against ${money(y.left / y.hours)}.` : "";
  return (
    <>
      <table className="compare" aria-label={`Load #${a.load_id} against load #${b.load_id}`}>
        <thead>
          <tr>
            <th />
            <th scope="col">Load #{a.load_id}</th>
            <th scope="col">Load #{b.load_id}</th>
          </tr>
        </thead>
        <tbody>
          {lines.map(([name, left, right]) => (
            <tr key={name}>
              <th scope="row">{name}</th>
              <td>{left}</td>
              <td>{right}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p>
        <strong>
          Load #{a.load_id} leaves {money(Math.abs(gap))} {gap >= 0 ? "more" : "less"} than load #{b.load_id}.
        </strong>
        {perHour}
        {gap < 0 && (a.rank < b.rank ? " It still scores higher, because the score also weighs pay per mile and empty miles." : "")}
      </p>
    </>
  );
}

type Props = {
  row: RankResult;
  rows: RankResult[];
  truck: Truck;
  diesel: number;
  scoreRunId: number;
  asked: boolean;
  onExplain: () => void;
  children: ReactNode;
};

export const WhyPanel = forwardRef<HTMLElement, Props>(function WhyPanel(
  { row, rows, truck, diesel, scoreRunId, asked, onExplain, children },
  ref,
) {
  const explain = useQuery({
    queryKey: explainKey(scoreRunId, row.load_id),
    queryFn: async () => {
      const data = await api.explain(scoreRunId, row.load_id);
      return data.explanations.find((e) => e.load_id === row.load_id)?.explanation_text ?? "";
    },
    enabled: asked,
    staleTime: Infinity,
    retry: false,
  });
  const [part, setPart] = useState<ScorePart["key"]>();
  const [otherId, setOtherId] = useState<number>();
  const { parts, lane, total } = scoreParts(row);
  const m = loadMoney(row, truck, diesel);
  const others = rows.filter((r) => r.load_id !== row.load_id).sort((a, b) => a.rank - b.rank);
  const other = others.find((r) => r.load_id === otherId);
  const next = others[0];

  return (
    <section ref={ref} className="panel why" aria-label={`Why load #${row.load_id}`} tabIndex={-1}>
      <h2>Why load #{row.load_id}</h2>
      <p className="muted">
        {route(row)} · ranked {row.rank} of {rows.length}
      </p>
      <p className="score">
        <strong>{money(m.left)}</strong> left after fuel
      </p>
      <p>
        It pays {money(m.pay)} and diesel costs about {money(m.fuel)}
        {m.hours !== undefined && `. The job takes about ${m.hours.toFixed(1)} driving hours`}
        {row.deadhead_miles >= 1 && `, including ${miles(row.deadhead_miles)} empty to collect it`}.
      </p>
      <div className="actions">{children}</div>

      {next && (
        <div className="comparing">
          {!other ? (
            <span data-guide="compare">
              <Button
                onClick={() => {
                  setOtherId(next.load_id);
                  completeStep("compare");
                }}
              >
                Compare with load #{next.load_id}
              </Button>
            </span>
          ) : (
            <>
              <Field label="Compare with">
                <select value={other.load_id} onChange={(e) => setOtherId(Number(e.target.value))}>
                  {others.map((r) => (
                    <option key={r.load_id} value={r.load_id}>
                      Load #{r.load_id}, ranked {r.rank}
                    </option>
                  ))}
                </select>
              </Field>
              <Compare a={row} b={other} truck={truck} diesel={diesel} />
              <Button variant="text" onClick={() => setOtherId(undefined)}>
                Close comparison
              </Button>
            </>
          )}
        </div>
      )}

      <h3>
        Score {total.toFixed(1)} out of 100
      </h3>
      <p className="muted">Press a part to see what it means for this load.</p>
      <ScoreBar row={row} />
      <ul className="parts">
        {parts.map((p) => (
          <li key={p.key}>
            <button type="button" aria-expanded={part === p.key} onClick={() => setPart(part === p.key ? undefined : p.key)}>
              <span className={`swatch part-${p.key}`} aria-hidden="true" />
              <span className="name">{p.label}</span>
              <span className="points">
                {p.points.toFixed(0)} of {p.max.toFixed(0)}
              </span>
              <span className="meter" aria-hidden="true">
                <i className={`part-${p.key}`} style={{ width: `${(p.points / p.max) * 100}%` }} />
              </span>
            </button>
            {part === p.key && <p>{sentence(p.key, row, truck, diesel)}</p>}
          </li>
        ))}
      </ul>
      {row.rate_benchmark && Math.abs(lane) >= 0.05 && (
        <p className="muted">
          {lane > 0 ? "Plus" : "Minus"} {Math.abs(lane).toFixed(1)} points: this load pays {lane > 0 ? "above" : "below"} the usual{" "}
          {perMile(row.rate_benchmark.lane_avg)} a mile for this destination.
        </p>
      )}

      {row.weather_risk && (
        <div className="notice notice-bad">
          <strong>{row.weather_reason?.startsWith("Demo") ? "Demo weather" : "Weather risk"}.</strong>{" "}
          {row.weather_reason}. With weather, the score is {((row.overall_adjusted ?? row.overall) * 100).toFixed(1)}.
        </div>
      )}
      {row.weather_status === "pending" && <p className="muted">Weather for this route has not been checked yet.</p>}

      {!asked && (
        <Button variant="text" onClick={onExplain}>
          Write it out
        </Button>
      )}
      {explain.isFetching && <Skeleton rows={2} label="Writing the explanation" />}
      {explain.isError && !explain.isFetching && <ErrorState error={explain.error} onRetry={() => explain.refetch()} />}
      {explain.data && (
        <>
          <h3>In words</h3>
          <p>{plain(explain.data)}</p>
        </>
      )}
    </section>
  );
});
