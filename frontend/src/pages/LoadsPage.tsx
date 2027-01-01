import { useMutation } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../api/client";
import type { RankResult } from "../api/client";
import { apiMessage } from "../api/errors";
import { explainKey, queryClient, refreshBookings, useAssignments, useRank } from "../api/queries";
import { capital, miles, money, perMile, words } from "../lib/format";
import { route } from "../lib/places";
import { useSelectedTruck } from "../lib/selection";
import { completeStep } from "../guide/steps";
import { plain } from "../lib/plain";
import { ScoreBar } from "../loads/ScoreBar";
import { WhyPanel } from "../loads/WhyPanel";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import { Facts, PageHead, Panel } from "../ui/Layout";
import { EmptyState, ErrorState, Notice, Skeleton } from "../ui/States";
import { COMPLIANCE_TONE } from "../lib/tones";
import { StatusTag } from "../ui/StatusTag";
import { Table } from "../ui/Table";
import type { Column } from "../ui/Table";
import { TruckSelect } from "../ui/TruckSelect";

const PAGE = 10;

const SORTS: Record<string, [string, (a: RankResult, b: RankResult) => number]> = {
  score: ["Best score", (a, b) => a.rank - b.rank],
  pay: ["Pay per mile", (a, b) => b.rate_per_mile - a.rate_per_mile],
  empty: ["Fewest empty miles", (a, b) => a.deadhead_miles - b.deadhead_miles],
  load: ["Load number", (a, b) => a.load_id - b.load_id],
};

export default function LoadsPage() {
  const { trucks, truck, setTruckId, ranked, markRanked } = useSelectedTruck();
  const truckId = truck?.id;
  const asked = truckId !== undefined && ranked.includes(truckId);
  const rank = useRank(truckId, asked);
  const assignments = useAssignments();
  const [picked, setPicked] = useState<number>();
  const [explained, setExplained] = useState<string[]>([]);
  const [visible, setVisible] = useState(PAGE);
  const [sort, setSort] = useState("score");
  const why = useRef<HTMLElement>(null);

  const first = rank.data?.pages[0];
  const all = rank.data?.pages.flatMap((p) => p.results) ?? [];
  const rows = all.slice(0, visible).sort(SORTS[sort][1]);
  const selected = all.find((r) => r.load_id === picked) ?? all[0];

  const offer = useMutation({
    mutationFn: (v: { loadId: number; truckId: number }) => api.createAssignment(v.loadId, v.truckId),
    onSuccess: (a) => {
      completeStep("offer", a.id);
      return refreshBookings();
    },
    // 409: lost a race. 400: someone already holds it. Either way, reload.
    onError: (e) => (e instanceof ApiError && (e.status === 409 || e.status === 400) ? refreshBookings() : undefined),
  });

  const topThree = useMutation({
    mutationFn: (scoreRunId: number) => api.explain(scoreRunId),
    onSuccess: (data) => {
      for (const e of data.explanations) {
        queryClient.setQueryData(explainKey(data.score_run_id, e.load_id), e.explanation_text);
      }
      setPicked(data.explanations[0]?.load_id);
    },
  });

  function runRank() {
    if (truckId === undefined) return;
    offer.reset();
    topThree.reset();
    setPicked(undefined);
    setVisible(PAGE);
    if (asked) void rank.refetch();
    else markRanked(truckId);
  }

  function showWhy(loadId: number) {
    setPicked(loadId);
    setExplained((ids) => [...ids, `${first?.score_run_id}:${loadId}`]);
    // Wait for the panel to show the new load, then move to it (phones).
    requestAnimationFrame(() => {
      why.current?.focus({ preventScroll: true });
      why.current?.scrollIntoView({ block: "nearest" });
    });
  }

  function more() {
    setVisible((v) => v + PAGE);
    if (visible + PAGE > all.length && rank.hasNextPage) void rank.fetchNextPage();
  }

  function booking(loadId: number) {
    return assignments.data?.find((a) => a.load === loadId && a.status !== "delivered");
  }

  function offerControl(loadId: number, variant: "primary" | "secondary") {
    const held = booking(loadId);
    if (held) return <StatusTag tone="strong">{`${capital(held.status)}, truck #${held.truck}`}</StatusTag>;
    const busy = offer.isPending && offer.variables.loadId === loadId;
    return (
      <Button
        variant={variant}
        className={variant === "primary" ? "" : "btn-small"}
        disabled={offer.isPending}
        onClick={() => offer.mutate({ loadId, truckId: truckId! })}
        aria-label={`Offer load #${loadId}`}
      >
        {busy ? "Offering…" : variant === "primary" ? "Offer this load" : "Offer"}
      </Button>
    );
  }

  // The tour's first step is done once a ranking is on screen.
  const ranksShown = !!first?.results.length;
  useEffect(() => {
    if (ranksShown) completeStep("rank");
  }, [ranksShown]);

  const columns: Column<RankResult>[] = [
    { header: "Rank", numeric: true, cell: (r) => r.rank },
    {
      header: "Load",
      main: true,
      cell: (r) => (
        <>
          <strong>Load #{r.load_id}</strong> {route(r)}
          <small>
            {r.miles != null && `${miles(r.miles)} · `}
            {r.rate_usd != null && money(r.rate_usd)}
          </small>
          {(r.weather_risk || (r.rate_benchmark && r.rate_benchmark.flag !== "near_market")) && (
            <span className="tags">
              {r.rate_benchmark && r.rate_benchmark.flag !== "near_market" && (
                <StatusTag tone={r.rate_benchmark.flag === "below_market" ? "bad" : "good"}>{words(r.rate_benchmark.flag)}</StatusTag>
              )}
              {r.weather_risk && (
                <StatusTag tone="bad" title={r.weather_reason}>
                  {r.weather_reason?.startsWith("Demo") ? "demo weather risk" : "weather risk"}
                </StatusTag>
              )}
            </span>
          )}
        </>
      ),
    },
    {
      header: "Score",
      cell: (r) => (
        <span className="score-cell">
          <strong>{(r.overall * 100).toFixed(1)}</strong>
          <ScoreBar row={r} />
        </span>
      ),
    },
    { header: "Pay per mile", numeric: true, cell: (r) => perMile(r.rate_per_mile) },
    { header: "Empty miles", numeric: true, cell: (r) => miles(r.deadhead_miles) },
    {
      header: "Actions",
      cell: (r) => (
        <span className="row-actions">
          <Button variant="text" onClick={() => showWhy(r.load_id)} aria-label={`Why load #${r.load_id}?`}>
            Why?
          </Button>
          {offerControl(r.load_id, "secondary")}
        </span>
      ),
    },
  ];

  const driver = truck?.driver;
  const state = driver?.compliance_state ?? "clear";

  return (
    <>
      <PageHead title="Loads" lead="Pick a truck to see which load earns the most, and why." />
      {trucks.isPending && <Skeleton label="Loading trucks" />}
      {trucks.isError && <ErrorState error={trucks.error} onRetry={() => trucks.refetch()} />}
      {trucks.data?.length === 0 && <EmptyState title="No trucks yet">Add a truck and driver in the API, then reload.</EmptyState>}
      {truck && (
        <Panel className="toolbar">
          <TruckSelect
            trucks={trucks.data!}
            value={truck.id}
            onChange={(id) => {
              setTruckId(id);
              setPicked(undefined);
              setVisible(PAGE);
              offer.reset();
              topThree.reset();
            }}
          />
          <span data-guide="rank">
            <Button variant={first ? "secondary" : "primary"} onClick={runRank} disabled={rank.isFetching}>
              {rank.isFetching ? "Ranking…" : "Rank loads"}
            </Button>
          </span>
          <Button onClick={() => topThree.mutate(first!.score_run_id)} disabled={!first?.results.length || topThree.isPending}>
            {topThree.isPending ? "Explaining…" : "Explain top 3"}
          </Button>
        </Panel>
      )}
      {driver && (
        <Facts
          label="Selected driver"
          items={[
            ["May still drive", `${driver.hos_hours_remaining} hours today`],
            ["Reliability", `${Math.round((driver.reliability_score ?? 0) * 100)}%`],
            [
              "Compliance",
              <>
                <StatusTag tone={COMPLIANCE_TONE[state]}>{state}</StatusTag>
                {driver.compliance_reason && <small>{plain(driver.compliance_reason)}</small>}
              </>,
            ],
            ["Preferred markets", driver.preferred_markets.join(", ") || "None"],
          ]}
        />
      )}

      {offer.isError && <Notice bad>{plain(apiMessage(offer.error))}</Notice>}
      {offer.isSuccess && (
        <Notice>
          Load #{offer.data.load} offered to truck #{offer.data.truck}. <Link to="/assignments">Track it in Assignments</Link>
        </Notice>
      )}
      {topThree.isError && <Notice bad>{apiMessage(topThree.error)}</Notice>}

      {truck && !asked && (
        <EmptyState title="No ranking yet">Choose a truck above, then press Rank loads.</EmptyState>
      )}
      {asked && rank.isPending && <Skeleton rows={6} label="Ranking loads" />}
      {asked && rank.isError && <ErrorState error={rank.error} onRetry={() => rank.refetch()} />}
      {first && all.length === 0 && (
        <EmptyState title="No load fits this truck">
          Nothing matches its trailer and the driver's hours. Pick another truck.
        </EmptyState>
      )}

      {first && selected && truck && (
        <div className="split">
          <Panel title="Ranked loads" className="dense">
            <Field label="Sort by" className="sort">
              <select value={sort} onChange={(e) => setSort(e.target.value)}>
                {Object.entries(SORTS).map(([key, [label]]) => (
                  <option key={key} value={key}>
                    {label}
                  </option>
                ))}
              </select>
            </Field>
            <Table
              label="Ranked loads"
              columns={columns}
              rows={rows}
              rowKey={(r) => r.load_id}
              selected={(r) => r.load_id === selected.load_id}
            />
            {(visible < all.length || rank.hasNextPage) && (
              <Button onClick={more} disabled={rank.isFetching}>
                Load more ({rows.length} of {first.total ?? all.length})
              </Button>
            )}
          </Panel>
          <WhyPanel
            ref={why}
            key={selected.load_id}
            row={selected}
            rows={all}
            diesel={first.diesel_usd_per_gal}
            truck={truck}
            scoreRunId={first.score_run_id}
            asked={explained.includes(`${first.score_run_id}:${selected.load_id}`) || queryClient.getQueryData(explainKey(first.score_run_id, selected.load_id)) !== undefined}
            onExplain={() => showWhy(selected.load_id)}
          >
            <span data-guide="offer" className="offer-slot">
              {offerControl(selected.load_id, "primary")}
            </span>
          </WhyPanel>
        </div>
      )}
      {first?.best_pair && (
        <Facts
          label="Best round trip"
          items={[
            ["Best round trip", `Load #${first.best_pair.outbound_id} out, #${first.best_pair.return_id} back`],
            ["Left per driving hour", `$${first.best_pair.combined_score.toFixed(2)} after fuel`],
            ["Empty miles", miles(first.best_pair.total_deadhead_miles)],
            ["Total pay", money(first.best_pair.total_rate_usd)],
          ]}
        />
      )}
    </>
  );
}
