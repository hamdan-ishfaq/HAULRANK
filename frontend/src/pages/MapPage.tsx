import { useMutation, useQuery } from "@tanstack/react-query";
import { Component, lazy, Suspense, useEffect } from "react";
import type { ReactNode } from "react";
import { api } from "../api/client";
import { apiMessage } from "../api/errors";
import { refreshBookings } from "../api/queries";
import { completeStep, useGuide } from "../guide/steps";
import { miles } from "../lib/format";
import { POLL_MS, isStale, lastSeenLabel, startPolling } from "../tracking/tracking";
import { Button } from "../ui/Button";
import { PageHead, Panel } from "../ui/Layout";
import { EmptyState, ErrorState, Notice, Skeleton } from "../ui/States";
import { StatusTag } from "../ui/StatusTag";

const TruckMap = lazy(() => import("../tracking/TruckMap"));

// If the map chunk fails to load, show the list without the map.
class MapBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    if (this.state.failed) return <p>Map could not load. The list still works.</p>;
    return this.props.children;
  }
}

export default function MapPage() {
  const tracking = useQuery({
    queryKey: ["tracking"],
    queryFn: api.trackedTrucks,
    // startPolling below owns the timing: every 10 s, only while the tab is visible.
    refetchOnWindowFocus: false,
  });
  const { refetch } = tracking;
  useEffect(() => startPolling(() => void refetch({ cancelRefetch: false }), POLL_MS), [refetch]);

  const confirm = useMutation({
    mutationFn: (assignmentId: number) => api.patchAssignment(assignmentId, "delivered"),
    onSuccess: (a) => completeStep("deliver", a.id),
    onSettled: () => refreshBookings(),
  });

  // Demo only: move the truck along in a few visible jumps, flagged simulated.
  const drive = useMutation({
    mutationFn: async (assignmentId: number) => {
      for (const progress of [0.25, 0.5, 0.75, 1]) {
        await api.simulateDrive(assignmentId, progress);
        await refetch();
        if (progress < 1) await new Promise((r) => setTimeout(r, 900));
      }
      return assignmentId;
    },
    onSuccess: (id) => completeStep("drive", id),
  });
  const guide = useGuide();
  const demo = localStorage.getItem("user") === "demo";

  const trucks = tracking.data?.trucks ?? [];
  const moving = trucks.flatMap((t) => (t.assignment?.status === "dispatched" ? [t.assignment] : []));
  const guided = moving.find((a) => a.id === guide.assignmentId) ?? moving[0];
  const now = tracking.dataUpdatedAt;

  return (
    <>
      <PageHead title="Map" lead="Where each truck is now. Fixes marked simulated are demo data, not a real truck." />
      {confirm.isError && <Notice bad>Could not confirm delivery. {apiMessage(confirm.error)}</Notice>}
      {drive.isError && <Notice bad>{apiMessage(drive.error)}</Notice>}
      {confirm.isSuccess && <Notice>Load #{confirm.data.load} marked delivered.</Notice>}
      {tracking.isPending && <Skeleton rows={6} label="Loading positions" />}
      {tracking.isError && <ErrorState error={tracking.error} onRetry={() => tracking.refetch()} />}
      {tracking.data && trucks.length === 0 && <EmptyState title="No trucks yet">Add a truck to see it here.</EmptyState>}
      {trucks.length > 0 && (
        <div className="split">
          <Panel title="Map" className="dense map-panel">
            <MapBoundary>
              <Suspense fallback={<Skeleton label="Loading map" />}>
                <TruckMap trucks={trucks} now={now} />
              </Suspense>
            </MapBoundary>
            {trucks.every((t) => !t.position) && (
              <p className="muted">No positions yet. They appear once a truck on an accepted load reports in.</p>
            )}
          </Panel>
          <Panel title="Trucks" className="dense">
            <ul className="list">
              {trucks.map((t) => {
                const p = t.position;
                const a = t.assignment;
                const stale = p ? isStale(p.recorded_at, now) : true;
                return (
                  <li key={t.truck}>
                    <strong>Truck #{t.truck}</strong>
                    <span className="tags">
                      {!p && <StatusTag tone="dashed">no position yet</StatusTag>}
                      {p && <StatusTag tone={stale ? "neutral" : "strong"}>{stale ? lastSeenLabel(p.age_seconds) : "live"}</StatusTag>}
                      {p?.simulated && <StatusTag tone="dashed">simulated</StatusTag>}
                    </span>
                    {a && (
                      <p>
                        {a.status}
                        {a.distance_to_dest_mi != null && ` · ${miles(a.distance_to_dest_mi)} to go`}
                        {a.eta && ` · about ${new Date(a.eta).toLocaleTimeString([], { timeStyle: "short" })}, straight line`}
                      </p>
                    )}
                    {!a && <p>No job on the road. Offer a load on the Loads page.</p>}
                    {a?.status === "accepted" && <p>Waiting to leave. Mark it dispatched on the Assignments page.</p>}
                    {a?.status === "dispatched" && demo && !a.suggest_delivered && (
                      <span data-guide={a.id === guided?.id ? "drive" : undefined}>
                        <Button disabled={drive.isPending} onClick={() => drive.mutate(a.id)}>
                          {drive.isPending && drive.variables === a.id ? "Driving…" : "Play the drive"}
                        </Button>
                      </span>
                    )}
                    {a?.suggest_delivered && (
                      <>
                        <p>Near the destination. Delivered?</p>
                        <span data-guide={a.id === guided?.id ? "deliver" : undefined}>
                        <Button variant="primary" disabled={confirm.isPending || drive.isPending} onClick={() => confirm.mutate(a.id)}>
                          {confirm.isPending ? "Saving…" : "Confirm delivered"}
                        </Button>
                        </span>
                      </>
                    )}
                  </li>
                );
              })}
            </ul>
          </Panel>
        </div>
      )}
    </>
  );
}
