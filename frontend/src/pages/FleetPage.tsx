import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { ComplianceSummary } from "../api/client";
import { useAnalytics, useCompliance, useLoads } from "../api/queries";
import { miles, money } from "../lib/format";
import { plain } from "../lib/plain";
import { route } from "../lib/places";
import { Button } from "../ui/Button";
import { Facts, PageHead, Panel } from "../ui/Layout";
import { EmptyState, ErrorState, Skeleton } from "../ui/States";
import { COMPLIANCE_TONE } from "../lib/tones";
import { StatusTag } from "../ui/StatusTag";
import { Table } from "../ui/Table";

export default function FleetPage() {
  const plan = useQuery({
    queryKey: ["fleet-plan"],
    queryFn: () => api.fleetOptimize("mip"),
    enabled: false,
    staleTime: Infinity,
    gcTime: Infinity,
  });
  const analytics = useAnalytics();
  const compliance = useCompliance();
  const loads = useLoads(plan.data?.assignments.map((p) => p.load_id) ?? []);
  const data = plan.data;

  return (
    <>
      <PageHead title="Fleet plan" lead="Give every truck a load at once, and see who may be dispatched.">
        <Button variant="primary" onClick={() => plan.refetch()} disabled={plan.isFetching}>
          {plan.isFetching ? "Optimizing…" : "Optimize fleet"}
        </Button>
      </PageHead>

      {analytics.isPending && <Skeleton rows={2} label="Loading figures" />}
      {analytics.isError && <ErrorState error={analytics.error} onRetry={() => analytics.refetch()} />}
      {analytics.data && (
        <Facts
          label="Fleet figures"
          items={[
            ["Offers accepted", `${Math.round(analytics.data.acceptance_rate * 100)}%`],
            ["Average empty", miles(analytics.data.avg_deadhead_miles)],
            ["Delivered", analytics.data.delivered_count],
            ["Average score", `${(analytics.data.avg_score_all * 100).toFixed(0)} all, ${(analytics.data.avg_score_accepted * 100).toFixed(0)} accepted`],
          ]}
        />
      )}

      <Panel title="Plan" className="dense">
        {!data && !plan.isFetching && !plan.isError && (
          <p className="muted">No plan yet. Press Optimize fleet to match trucks and loads for the highest total score.</p>
        )}
        {plan.isFetching && <Skeleton label="Optimizing" />}
        {plan.isError && !plan.isFetching && <ErrorState error={plan.error} onRetry={() => plan.refetch()} />}
        {data && !plan.isFetching && (
          <>
            <p className="muted">
              Total score of this plan: {(data.objective_value * 100).toFixed(0)}.
              {data.baseline_comparison &&
                (data.baseline_comparison.matches
                  ? " A second method (Hungarian) reaches the same total."
                  : " A second method (Hungarian) reaches a different total, because it ignores committed loads or hours.")}
            </p>
            {data.assignments.length === 0 ? (
              <EmptyState title="No new matches">No free truck can take a load within its hours. Deliver a running job on the Assignments page, then optimize again.</EmptyState>
            ) : (
              <Table
                label="Planned loads"
                rows={data.assignments}
                rowKey={(p) => p.truck_id}
                columns={[
                  { header: "Truck", cell: (p) => <strong>Truck #{p.truck_id}</strong> },
                  {
                    header: "Load",
                    main: true,
                    cell: (p) => {
                      const load = loads.get(p.load_id);
                      return (
                        <>
                          Load #{p.load_id}
                          {load && ` · ${route(load)} · ${money(load.rate_usd)}`}
                        </>
                      );
                    },
                  },
                  { header: "Score", numeric: true, cell: (p) => (p.score * 100).toFixed(1) },
                ]}
              />
            )}
            {data.locked_assignments.length > 0 && (
              <p>Already committed: {data.locked_assignments.map((l) => `truck #${l.truck_id} on load #${l.load_id}`).join(", ")}</p>
            )}
            {data.constraints_summary.length > 0 && <p className="muted">Rules applied: {data.constraints_summary.map(plain).join("; ")}</p>}
          </>
        )}
      </Panel>

      <Panel title="Compliance" className="dense">
        {compliance.isPending && <Skeleton label="Loading compliance" />}
        {compliance.isError && <ErrorState error={compliance.error} onRetry={() => compliance.refetch()} />}
        {compliance.data?.drivers.length === 0 && <EmptyState title="No drivers yet">Add a truck and driver in the API, then reload.</EmptyState>}
        {!!compliance.data?.drivers.length && (
          <Table<ComplianceSummary["drivers"][number]>
            label="Driver compliance"
            rows={compliance.data.drivers}
            rowKey={(d) => d.truck_id}
            columns={[
              { header: "Truck", cell: (d) => <strong>Truck #{d.truck_id}</strong> },
              { header: "State", cell: (d) => <StatusTag tone={COMPLIANCE_TONE[d.compliance_state]}>{d.compliance_state}</StatusTag> },
              { header: "Reason", main: true, cell: (d) => d.compliance_reason ? plain(d.compliance_reason) : "No problems" },
              { header: "Reliability", numeric: true, cell: (d) => `${Math.round(d.reliability_score * 100)}%` },
              {
                header: "May take",
                cell: (d) => (!d.can_dispatch ? "Nothing" : d.high_value_allowed ? "Any load" : "Loads under $2,000"),
              },
            ]}
          />
        )}
      </Panel>

      {analytics.data && (
        <Panel title="Delivered revenue" className="dense">
          <Table
            label="Delivered revenue by truck"
            rows={analytics.data.revenue_by_truck}
            rowKey={(r) => r.truck_id}
            columns={[
              { header: "Truck", cell: (r) => `Truck #${r.truck_id}` },
              { header: "Revenue", numeric: true, cell: (r) => money(r.revenue_usd) },
            ]}
          />
        </Panel>
      )}
    </>
  );
}
