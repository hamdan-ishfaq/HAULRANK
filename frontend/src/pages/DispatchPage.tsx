import {
  AppBar,
  Box,
  Button,
  Chip,
  CircularProgress,
  Collapse,
  FormControl,
  InputLabel,
  LinearProgress,
  MenuItem,
  Select,
  Stack,
  TextField,
  Toolbar,
  Typography,
} from "@mui/material";
import { DataGrid } from "@mui/x-data-grid";
import type { GridColDef } from "@mui/x-data-grid";
import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ApiError, api, logout } from "../api/client";
import type {
  Assignment,
  RankResponse,
  RankResult,
  Truck,
} from "../api/client";
import AssignmentBoard from "../components/AssignmentBoard";

const TrackingPanel = lazy(() => import("../tracking/TrackingPanel"));

const NEXT: Record<string, string | null> = {
  offered: "accepted",
  accepted: "dispatched",
  dispatched: "delivered",
  delivered: null,
};

const COMPLIANCE_CHIP: Record<
  string,
  { label: string; color: "success" | "warning" | "error" | "default" | "info" }
> = {
  clear: { label: "clear", color: "success" },
  watch: { label: "watch", color: "info" },
  restricted: { label: "restricted", color: "warning" },
  suspended: { label: "suspended", color: "error" },
};

// Server error text: the DRF "detail" field when the body is JSON, else the raw error.
function apiMessage(e: unknown): string {
  if (e instanceof ApiError) {
    try {
      const detail = JSON.parse(e.body).detail;
      if (typeof detail === "string") return detail;
    } catch {
      // body is not JSON
    }
  }
  return String(e);
}

function FactorChips({ row }: { row: RankResult }) {
  const items = [
    { label: "rate", v: row.rate_per_mile_score, color: "success" as const },
    { label: "deadhead", v: 1 - row.deadhead_penalty, color: "warning" as const },
    { label: "fuel (net/mi)", v: row.fuel_efficiency_score, color: "info" as const },
    { label: "HOS", v: row.hos_feasibility, color: "secondary" as const },
    { label: "market", v: row.market_preference_score, color: "primary" as const },
  ];
  return (
    <Stack direction="row" gap={0.5} flexWrap="wrap">
      {items.map((i) => (
        <Chip
          key={i.label}
          size="small"
          color={i.color}
          variant="outlined"
          label={`${i.label} ${(i.v * 100).toFixed(0)}`}
        />
      ))}
    </Stack>
  );
}

export default function DispatchPage() {
  const nav = useNavigate();
  const [trucks, setTrucks] = useState<Truck[]>([]);
  const [truckId, setTruckId] = useState<number | "">("");
  const [rank, setRank] = useState<RankResponse | null>(null);
  const [explanations, setExplanations] = useState<Record<number, string>>({});
  const [explainLoading, setExplainLoading] = useState<Record<number, boolean>>({});
  const [expanded, setExpanded] = useState<number | null>(null);
  const [assignments, setAssignments] = useState<Assignment[]>([]);
  const [busy, setBusy] = useState(false);
  const [offeringLoadId, setOfferingLoadId] = useState<number | null>(null);
  const [advancingId, setAdvancingId] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [copilotMsg, setCopilotMsg] = useState("dry van loads to TX that net at least 2000");
  const [copilotOut, setCopilotOut] = useState("");
  const [fleetOpt, setFleetOpt] = useState<{
    solver: string;
    objective_value: number;
    assignments: { truck_id: number; load_id: number; score: number }[];
    constraints_summary: string[];
    baseline_comparison?: { matches: boolean; reason: string; hungarian_objective: number };
    locked_assignments: { truck_id: number; load_id: number }[];
  } | null>(null);
  const [analytics, setAnalytics] = useState<{
    revenue_by_truck: { truck_id: number; revenue_usd: number }[];
    acceptance_rate: number;
    avg_deadhead_miles: number;
    avg_score_all: number;
    avg_score_accepted: number;
    delivered_count: number;
  } | null>(null);

  const selected = trucks.find((t) => t.id === truckId);

  useEffect(() => {
    api
      .trucks()
      .then((t) => {
        setTrucks(t);
        if (t[0]) setTruckId(t[0].id);
      })
      .catch((e) => setError(String(e)));
    api.assignments().then(setAssignments).catch(() => undefined);
    api.analytics().then(setAnalytics).catch(() => undefined);
  }, []);

  async function runRank() {
    if (truckId === "") return;
    setBusy(true);
    setError("");
    setExplanations({});
    try {
      const data = await api.rank(Number(truckId));
      setRank(data);
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }

  async function loadMore() {
    if (truckId === "" || rank?.next_offset == null) return;
    setBusy(true);
    try {
      const next = await api.rank(Number(truckId), rank.next_offset);
      setRank((prev) => prev && { ...prev, results: [...prev.results, ...next.results], next_offset: next.next_offset, total: next.total });
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }

  async function loadExplain(targetLoadId?: number) {
    if (!rank) return;
    if (targetLoadId != null) {
      setExplainLoading((prev) => ({ ...prev, [targetLoadId]: true }));
    } else {
      setBusy(true);
    }
    try {
      const data = await api.explain(rank.score_run_id, targetLoadId);
      setExplanations((prev) => {
        const next = { ...prev };
        for (const e of data.explanations) next[e.load_id] = e.explanation_text;
        return next;
      });
    } catch (e) {
      setError(String(e));
    } finally {
      if (targetLoadId != null) {
        setExplainLoading((prev) => ({ ...prev, [targetLoadId]: false }));
      } else {
        setBusy(false);
      }
    }
  }

  async function askCopilot() {
    if (truckId === "") return;
    setBusy(true);
    setError("");
    try {
      const data = await api.copilot(Number(truckId), copilotMsg);
      setCopilotOut(
        `${data.narration}\n\nFilters: ${JSON.stringify(data.filters)} · hits: ${data.results.length}`,
      );
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }

  async function runFleetOpt() {
    setBusy(true);
    setError("");
    try {
      const data = await api.fleetOptimize("mip");
      setFleetOpt(data);
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }

  // Reload the ranked loads and the assignment board after a lost race.
  async function reloadBoard() {
    const [assigned, ranked] = await Promise.all([
      api.assignments(),
      truckId === "" ? null : api.rank(Number(truckId)),
    ]);
    setAssignments(assigned);
    if (ranked) setRank(ranked);
  }

  async function offer(loadId: number) {
    if (truckId === "" || offeringLoadId !== null) return;
    setOfferingLoadId(loadId);
    setError("");
    try {
      const a = await api.createAssignment(loadId, Number(truckId));
      setAssignments((prev) => [...prev, a]);
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        await reloadBoard().catch(() => undefined);
      }
      setError(apiMessage(e));
    } finally {
      setOfferingLoadId(null);
    }
  }

  async function advance(a: Assignment) {
    const next = NEXT[a.status];
    if (!next || advancingId !== null) return;
    setAdvancingId(a.id);
    setError("");
    try {
      const updated = await api.patchAssignment(a.id, next);
      setAssignments((prev) => prev.map((x) => (x.id === a.id ? updated : x)));
    } catch (e) {
      setError(apiMessage(e));
      api.assignments().then(setAssignments).catch(() => undefined);
    } finally {
      setAdvancingId(null);
    }
  }

  const columns: GridColDef[] = useMemo(
    () => [
      { field: "rank", headerName: "#", width: 60 },
      { field: "load_id", headerName: "Load", width: 80 },
      {
        field: "overall",
        headerName: "Score",
        width: 160,
        renderCell: (p) => (
          <Box width="100%" pr={1}>
            <Typography variant="caption">{(Number(p.value) * 100).toFixed(1)}%</Typography>
            <LinearProgress variant="determinate" value={Number(p.value) * 100} />
          </Box>
        ),
      },
      {
        field: "rate_per_mile",
        headerName: "$/mi",
        width: 80,
        valueFormatter: (v: number) => v?.toFixed?.(2) ?? v,
      },
      {
        field: "deadhead_miles",
        headerName: "DH mi",
        width: 80,
        valueFormatter: (v: number) => v?.toFixed?.(0) ?? v,
      },
      {
        field: "factors",
        headerName: "Factors",
        flex: 1,
        minWidth: 280,
        sortable: false,
        renderCell: (p) => <FactorChips row={p.row as RankResult} />,
      },
      {
        field: "rate_benchmark",
        headerName: "Market",
        width: 120,
        renderCell: (p) => {
          const flag = p.row.rate_benchmark?.flag;
          if (!flag) return "—";
          const color =
            flag === "above_market" ? "success" : flag === "below_market" ? "error" : "default";
          return <Chip size="small" color={color as "success" | "error" | "default"} label={flag.replace("_", " ")} />;
        },
      },
      {
        field: "weather_risk",
        headerName: "Risk",
        width: 140,
        renderCell: (p) =>
          p.row.weather_risk ? (
            <Chip size="small" color="error" label="weather risk" title={p.row.weather_reason} />
          ) : (
            "—"
          ),
      },
      {
        field: "actions",
        headerName: "",
        width: 200,
        sortable: false,
        renderCell: (p) => (
          <Stack direction="row" gap={1}>
            <Button
              size="small"
              onClick={() => {
                const loadId = p.row.load_id;
                setExpanded(loadId);
                if (!explanations[loadId]) {
                  loadExplain(loadId);
                }
              }}
            >
              Why?
            </Button>
            <Button
              size="small"
              variant="outlined"
              disabled={offeringLoadId === p.row.load_id}
              onClick={() => offer(p.row.load_id)}
            >
              Offer
            </Button>
          </Stack>
        ),
      },
    ],
    [truckId, rank, explanations, offeringLoadId],
  );

  return (
    <Box>
      <AppBar position="static" elevation={0} color="transparent">
        <Toolbar>
          <Typography variant="h4" sx={{ flexGrow: 1, fontSize: "1.5rem" }}>
            HaulRank
          </Typography>
          <Button
            color="inherit"
            onClick={() => {
              void logout();
              nav("/login");
            }}
          >
            Sign out
          </Button>
        </Toolbar>
      </AppBar>

      <Box px={3} py={2}>
        <Stack direction={{ xs: "column", md: "row" }} gap={2} alignItems="center" mb={2}>
          <FormControl sx={{ minWidth: 280 }}>
            <InputLabel>Truck</InputLabel>
            <Select
              label="Truck"
              value={truckId}
              onChange={(e) => setTruckId(e.target.value as number)}
            >
{trucks.map((t) => (
                  <MenuItem key={t.id} value={t.id}>
                    #{t.id} {t.equipment_type} · HOS{" "}
                    {t.driver?.hos_hours_remaining ?? "?"}h · rel{" "}
                    {((t.driver?.reliability_score ?? 0) * 100).toFixed(0)}% ·{" "}
                    {t.driver?.compliance_state ?? "clear"} · (
                    {t.current_lat.toFixed(2)}, {t.current_lon.toFixed(2)})
                  </MenuItem>
                ))}
            </Select>
          </FormControl>
          <Button variant="contained" onClick={runRank} disabled={busy || truckId === ""}>
            Rank loads
          </Button>
          <Button
            variant="outlined"
            onClick={() => loadExplain()}
            disabled={busy || !rank}
          >
            Explain top 3
          </Button>
          <Button variant="outlined" onClick={runFleetOpt} disabled={busy}>
            Optimize fleet
          </Button>
          {selected?.driver && (
            <Stack direction="row" gap={1} alignItems="center">
              <Chip
                size="small"
                label={
                  COMPLIANCE_CHIP[selected.driver.compliance_state ?? "clear"]?.label ??
                  "clear"
                }
                color={
                  COMPLIANCE_CHIP[selected.driver.compliance_state ?? "clear"]?.color ??
                  "default"
                }
              />
              <Typography color="text.secondary" variant="body2">
                Preferred: {(selected.driver.preferred_markets || []).join(", ") || "—"}
                {selected.driver.compliance_reason
                  ? ` · ${selected.driver.compliance_reason}`
                  : ""}
              </Typography>
            </Stack>
          )}
        </Stack>

        {error && (
          <Typography color="error" mb={2}>
            {error}
          </Typography>
        )}
        {busy && <LinearProgress sx={{ mb: 2 }} />}

        {rank?.best_pair && (
          <Box mb={2} p={2} bgcolor="#e8f0ec" borderRadius={1}>
            <Typography variant="subtitle1">Best round-trip</Typography>
            <Typography variant="body2">
              Outbound load #{rank.best_pair.outbound_id} + return #{rank.best_pair.return_id} ·
              combined ${rank.best_pair.combined_score.toFixed(2)}/hr · deadhead{" "}
              {rank.best_pair.total_deadhead_miles.toFixed(0)} mi · revenue $
              {rank.best_pair.total_rate_usd.toFixed(0)}
            </Typography>
          </Box>
        )}

        <Box height={420} mb={2}>
          <DataGrid
            rows={rank?.results ?? []}
            columns={columns}
            getRowId={(r) => r.load_id}
            disableRowSelectionOnClick
            pageSizeOptions={[10, 25]}
            initialState={{ pagination: { paginationModel: { pageSize: 10 } } }}
          />
        </Box>
        {rank?.next_offset != null && (
          <Button variant="outlined" onClick={loadMore} disabled={busy} sx={{ mb: 2 }}>
            Load more ({rank.results.length} of {rank.total})
          </Button>
        )}

        <Collapse in={expanded != null}>
          <Box mb={3} p={2} bgcolor="background.paper" borderRadius={1} border="1px solid #e0e0e0">
            <Typography variant="subtitle1" gutterBottom fontWeight="bold">
              Why load #{expanded}?
            </Typography>
            {rank &&
              (() => {
                const row = rank.results.find((r) => r.load_id === expanded);
                if (!row) return null;
                const isRowLoading = explainLoading[row.load_id];
                return (
                  <>
                    <FactorChips row={row} />
                    <Typography mt={1} variant="body2" color="text.secondary">
                      overall={row.overall.toFixed(3)} · $/mi={row.rate_per_mile.toFixed(2)} ·
                      deadhead={row.deadhead_miles.toFixed(1)} mi
                    </Typography>
                    {isRowLoading ? (
                      <Stack direction="row" gap={1} alignItems="center" mt={1.5}>
                        <CircularProgress size={18} />
                        <Typography variant="body2" color="text.secondary">
                          Generating grounded explanation for load #{row.load_id}...
                        </Typography>
                      </Stack>
                    ) : (
                      <Typography mt={1.5} variant="body1">
                        {explanations[row.load_id] ||
                          "Click “Why?” on any row or “Explain top 3” for an LLM narration of stored numbers."}
                      </Typography>
                    )}
                  </>
                );
              })()}
            <Button sx={{ mt: 1 }} size="small" onClick={() => setExpanded(null)}>
              Close
            </Button>
          </Box>
        </Collapse>

        {fleetOpt && (
          <Box mb={2} p={2} bgcolor="#eef2f0" borderRadius={1}>
            <Typography variant="subtitle1">
              Fleet-optimal assignments ({fleetOpt.solver}) · obj{" "}
              {fleetOpt.objective_value.toFixed(3)}
            </Typography>
            {fleetOpt.locked_assignments?.length > 0 && (
              <Typography variant="body2" color="text.secondary" mb={0.5}>
                Locked:{" "}
                {fleetOpt.locked_assignments
                  .map((l) => `T#${l.truck_id}→L#${l.load_id}`)
                  .join(", ")}
              </Typography>
            )}
            {fleetOpt.assignments.map((p) => (
              <Typography key={`${p.truck_id}-${p.load_id}`} variant="body2">
                Truck #{p.truck_id} → load #{p.load_id} (score {p.score.toFixed(3)})
              </Typography>
            ))}
            {fleetOpt.constraints_summary?.length > 0 && (
              <Typography variant="caption" display="block" mt={1} color="text.secondary">
                Constraints: {fleetOpt.constraints_summary.join("; ")}
              </Typography>
            )}
            {fleetOpt.baseline_comparison && (
              <Typography variant="caption" display="block" color="text.secondary">
                vs Hungarian: {fleetOpt.baseline_comparison.reason}
              </Typography>
            )}
          </Box>
        )}

        {analytics && (
          <Box mb={2} p={2} bgcolor="#f7f4ee" borderRadius={1}>
            <Typography variant="subtitle1" gutterBottom>
              Fleet analytics
            </Typography>
            <Typography variant="body2">
              Acceptance {(analytics.acceptance_rate * 100).toFixed(0)}% · avg deadhead{" "}
              {analytics.avg_deadhead_miles} mi · delivered {analytics.delivered_count} · avg score
              all {analytics.avg_score_all.toFixed(2)} / accepted{" "}
              {analytics.avg_score_accepted.toFixed(2)}
            </Typography>
            {analytics.revenue_by_truck.map((r) => (
              <Typography key={r.truck_id} variant="body2">
                Truck #{r.truck_id} revenue ${r.revenue_usd.toFixed(0)}
              </Typography>
            ))}
          </Box>
        )}

        <Typography variant="h6" gutterBottom>
          Dispatcher copilot
        </Typography>
        <Stack direction={{ xs: "column", md: "row" }} gap={1} mb={2}>
          <TextField
            fullWidth
            size="small"
            value={copilotMsg}
            onChange={(e) => setCopilotMsg(e.target.value)}
            placeholder="what gets me to Texas and nets $2000?"
          />
          <Button variant="contained" onClick={askCopilot} disabled={busy || truckId === ""}>
            Ask
          </Button>
        </Stack>
        {copilotOut && (
          <Typography variant="body2" mb={3} whiteSpace="pre-wrap">
            {copilotOut}
          </Typography>
        )}

        <Typography variant="h6" gutterBottom>
          Assignments
        </Typography>
        <AssignmentBoard items={assignments} onAdvance={advance} />

        <Box mt={3}>
          <Suspense fallback={<LinearProgress />}>
            <TrackingPanel />
          </Suspense>
        </Box>
      </Box>
    </Box>
  );
}
