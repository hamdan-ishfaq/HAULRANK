import { Alert, Box, Button, Chip, Stack, Typography } from "@mui/material";
import { Component, lazy, Suspense, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { api } from "../api/client";
import type { TrackedTruck } from "../api/client";
import { POLL_MS, isStale, lastSeenLabel, startPolling } from "./tracking";

const TruckMap = lazy(() => import("./TruckMap"));

// If the map chunk fails to load, show the list without the map.
class MapBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    if (this.state.failed) {
      return <Alert severity="info">Map could not load. The list below still works.</Alert>;
    }
    return this.props.children;
  }
}

export default function TrackingPanel() {
  const [trucks, setTrucks] = useState<TrackedTruck[]>([]);
  const [now, setNow] = useState(() => Date.now());
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState<number | null>(null);

  useEffect(
    () =>
      startPolling(() => {
        api
          .trackedTrucks()
          .then((r) => {
            setTrucks(r.trucks);
            setNow(Date.now());
            setError("");
          })
          .catch(() => setError("Could not load truck positions. Retrying."));
      }, POLL_MS),
    [],
  );

  async function confirmDelivered(assignmentId: number) {
    setBusyId(assignmentId);
    try {
      await api.patchAssignment(assignmentId, "delivered");
      setTrucks((prev) =>
        prev.map((t) =>
          t.assignment?.id === assignmentId ? { ...t, assignment: null } : t,
        ),
      );
    } catch {
      setError("Could not confirm delivery. Try again.");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <Box>
      <Typography variant="h6" gutterBottom>
        Live trucks
      </Typography>
      {error && (
        <Typography color="error" variant="body2" mb={1}>
          {error}
        </Typography>
      )}
      <MapBoundary>
        <Suspense fallback={<Typography variant="body2">Loading map…</Typography>}>
          <TruckMap trucks={trucks} now={now} />
        </Suspense>
      </MapBoundary>
      <Stack gap={1} mt={2}>
        {trucks.length === 0 && (
          <Typography variant="body2" color="text.secondary">
            No trucks yet.
          </Typography>
        )}
        {trucks.map((t) => {
          const p = t.position;
          const stale = p ? isStale(p.recorded_at, now) : true;
          const a = t.assignment;
          return (
            <Box key={t.truck} p={1.5} bgcolor="background.paper" borderRadius={1} border="1px solid #e0e0e0">
              <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap">
                <Typography fontWeight="bold">Truck #{t.truck}</Typography>
                {!p && <Chip size="small" label="no position yet" />}
                {p && (
                  <Chip
                    size="small"
                    color={stale ? "default" : "success"}
                    label={stale ? lastSeenLabel(p.age_seconds) : "live"}
                  />
                )}
                {p?.simulated && <Chip size="small" variant="outlined" color="info" label="simulated" />}
                {a && (
                  <Typography variant="body2" color="text.secondary">
                    {a.status} · {a.distance_to_dest_mi?.toFixed(1) ?? "?"} mi to destination · ETA{" "}
                    {a.eta ? new Date(a.eta).toLocaleTimeString() : "?"} (straight line)
                  </Typography>
                )}
              </Stack>
              {a?.suggest_delivered && (
                <Stack direction="row" gap={1} alignItems="center" mt={1}>
                  <Typography variant="body2">Near the destination. Delivered?</Typography>
                  <Button
                    size="small"
                    variant="contained"
                    disabled={busyId === a.id}
                    onClick={() => confirmDelivered(a.id)}
                  >
                    Confirm delivered
                  </Button>
                </Stack>
              )}
            </Box>
          );
        })}
      </Stack>
    </Box>
  );
}
