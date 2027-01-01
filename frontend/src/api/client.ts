const API_BASE = import.meta.env.VITE_API_BASE ?? "http://127.0.0.1:8000";

type Tokens = { access: string; refresh: string };

class ApiError extends Error {
  status: number;
  body: string;
  requestId: string;

  constructor(status: number, body: string, requestId = "") {
    super(status ? `${status} ${body}` : body);
    this.name = "ApiError";
    this.status = status;
    this.body = body;
    this.requestId = requestId;
  }
}

function authHeaders(): HeadersInit {
  const access = localStorage.getItem("access");
  return access
    ? { Authorization: `Bearer ${access}`, "Content-Type": "application/json" }
    : { "Content-Type": "application/json" };
}

// Access tokens last 5 minutes. On a 401 we refresh once and retry once.
// Refresh tokens rotate, so only one refresh may run at a time: concurrent
// 401s all wait on the same promise. Auth endpoints never trigger a refresh.
let refreshInFlight: Promise<string> | null = null;

function clearSession(): void {
  localStorage.removeItem("access");
  localStorage.removeItem("refresh");
}

function sessionExpired(): never {
  clearSession();
  window.location.replace("/login?expired=1");
  throw new ApiError(401, "Your session has expired. Please sign in again.");
}

function refreshAccess(): Promise<string> {
  refreshInFlight ??= doRefresh().finally(() => {
    refreshInFlight = null;
  });
  return refreshInFlight;
}

async function doRefresh(): Promise<string> {
  const refresh = localStorage.getItem("refresh");
  if (!refresh) return sessionExpired();
  let res: Response;
  try {
    res = await fetch(`${API_BASE}/api/auth/token/refresh/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh }),
    });
  } catch {
    // Offline or API down: keep the session, the caller shows the error.
    throw new ApiError(0, "Cannot reach the server to refresh your session. Check your connection.");
  }
  if (res.ok) {
    const tokens = (await res.json()) as Tokens;
    localStorage.setItem("access", tokens.access);
    localStorage.setItem("refresh", tokens.refresh);
    return tokens.access;
  }
  if (res.status >= 500 || res.status === 429) {
    throw new ApiError(res.status, "Could not refresh your session. Try again.");
  }
  // The refresh token was rejected (expired, blacklisted or already rotated).
  // Another tab may have rotated it a moment ago; if so, use its newer pair.
  const newerRefresh = localStorage.getItem("refresh");
  const newerAccess = localStorage.getItem("access");
  if (newerRefresh && newerRefresh !== refresh && newerAccess) return newerAccess;
  return sessionExpired();
}

async function req<T>(path: string, init?: RequestInit, retried = false): Promise<T> {
  const url = `${API_BASE}${path}`;
  let res: Response;
  try {
    res = await fetch(url, {
      ...init,
      headers: { ...authHeaders(), ...init?.headers },
    });
  } catch (err) {
    console.error("[HaulRank API] network failure", { url, API_BASE, err });
    throw new ApiError(0, "Cannot reach the server. Check your connection and try again.");
  }
  if (res.status === 401 && !retried && !path.startsWith("/api/auth/")) {
    await refreshAccess();
    return req<T>(path, init, true);
  }
  if (!res.ok) {
    const body = await res.text();
    const requestId = res.headers.get("X-Request-ID") || "";
    console.error("[HaulRank API] error response", {
      url,
      status: res.status,
      body,
      requestId,
    });
    throw new ApiError(res.status, body, requestId);
  }
  return res.json();
}

export async function health(): Promise<{ status: string }> {
  return req("/api/health/");
}

export async function login(username: string, password: string): Promise<Tokens> {
  const tokens = await req<Tokens>("/api/auth/token/", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
  localStorage.setItem("access", tokens.access);
  localStorage.setItem("refresh", tokens.refresh);
  localStorage.setItem("user", username);
  return tokens;
}

export async function logout(): Promise<void> {
  const refresh = localStorage.getItem("refresh");
  clearSession();
  if (!refresh) return;
  // Blacklist the refresh token on the server. Local sign-out already happened,
  // so a failed request here is not an error for the user.
  await fetch(`${API_BASE}/api/auth/logout/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh }),
  }).catch(() => undefined);
}

export type Driver = {
  hos_hours_remaining: number;
  home_base_lat: number;
  home_base_lon: number;
  preferred_markets: string[];
  no_go_markets: string[];
  hos_violations_90d?: number;
  inspection_pass_rate?: number;
  on_time_pct?: number;
  reliability_score?: number;
  compliance_state?: "clear" | "watch" | "restricted" | "suspended";
  compliance_reason?: string;
  compliance_checked_at?: string | null;
};

export type Truck = {
  id: number;
  equipment_type: string;
  current_lat: number;
  current_lon: number;
  mpg: number;
  driver: Driver | null;
};

export type RankResult = {
  rank: number;
  load_id: number;
  overall: number;
  rate_per_mile_score: number;
  deadhead_penalty: number;
  fuel_efficiency_score: number;
  hos_feasibility: number;
  market_preference_score: number;
  deadhead_miles: number;
  rate_per_mile: number;
  origin_lat: number;
  origin_lon: number;
  dest_lat: number;
  dest_lon: number;
  dest_market?: string;
  miles?: number;
  rate_usd?: number;
  est_transit_hours?: number;
  weather_risk?: boolean;
  weather_status?: string;
  weather_reason?: string;
  overall_adjusted?: number;
  rate_benchmark?: { z_score: number; flag: string; lane_avg: number };
  driver_reliability?: number;
};

export type RankResponse = {
  score_run_id: number;
  truck_id: number;
  diesel_usd_per_gal: number;
  compliance_state?: string;
  results: RankResult[];
  total?: number;
  offset?: number;
  next_offset?: number | null;
  best_single: RankResult | null;
  best_pair: {
    outbound_id: number;
    return_id: number;
    combined_score: number;
    total_deadhead_miles: number;
    total_hours: number;
    total_rate_usd: number;
  } | null;
};

export type Assignment = {
  id: number;
  load: number;
  truck: number;
  status: "offered" | "accepted" | "dispatched" | "delivered";
  status_history: { status: string; at: string; by?: string }[];
  /** Set only while the server's MCP connection is on. */
  tracking_code?: string | null;
};

export type Load = {
  id: number;
  origin_lat: number;
  origin_lon: number;
  dest_lat: number;
  dest_lon: number;
  dest_market: string;
  miles: number;
  rate_usd: number;
  equipment_type: string;
};

export type ComplianceSummary = {
  counts: Record<string, number>;
  drivers: {
    truck_id: number;
    compliance_state: string;
    compliance_reason: string;
    reliability_score: number;
    can_dispatch: boolean;
    high_value_allowed: boolean;
  }[];
};

export type TrackedTruck = {
  truck: number;
  position: {
    latitude: number;
    longitude: number;
    recorded_at: string;
    received_at: string;
    simulated: boolean;
    age_seconds: number;
  } | null;
  assignment: {
    id: number;
    status: "accepted" | "dispatched";
    dest_lat: number;
    dest_lon: number;
    distance_to_dest_mi: number | null;
    eta: string | null;
    suggest_delivered: boolean;
  } | null;
};

export const api = {
  trucks: () => req<Truck[]>("/api/trucks/"),
  rank: (truckId: number, offset = 0) =>
    req<RankResponse>(`/api/rank/?truck_id=${truckId}&offset=${offset}`, { method: "POST" }),
  explain: (scoreRunId: number, loadId?: number) =>
    req<{
      score_run_id: number;
      explanations: {
        rank: number;
        load_id: number;
        overall: number;
        explanation_text: string;
      }[];
    }>(`/api/rank/${scoreRunId}/explain/`, {
      method: "POST",
      body: loadId != null ? JSON.stringify({ load_id: loadId }) : undefined,
    }),
  copilot: (truckId: number, message: string) =>
    req<{
      filters: Record<string, unknown>;
      results: { load_id: number; overall: number; rate_per_mile: number; pays_usd?: number; left_after_fuel_usd?: number }[];
      best_pair: { outbound_id: number; return_id: number; combined_score: number } | null;
      narration: string;
    }>("/api/copilot/", {
      method: "POST",
      body: JSON.stringify({ truck_id: truckId, message }),
    }),
  load: (id: number) => req<Load>(`/api/loads/${id}/`),
  compliance: () => req<ComplianceSummary>("/api/compliance/"),
  assignments: () => req<Assignment[]>("/api/assignments/"),
  trackedTrucks: () => req<{ trucks: TrackedTruck[] }>("/api/tracking/trucks/"),
  createAssignment: (load: number, truck: number) =>
    req<Assignment>("/api/assignments/", {
      method: "POST",
      body: JSON.stringify({ load, truck }),
    }),
  // Demo account only: writes one position, flagged as simulated.
  simulateDrive: (assignment: number, progress: number) =>
    req<{ received: number }>("/api/tracking/simulate/", {
      method: "POST",
      body: JSON.stringify({ assignment, progress }),
    }),
  patchAssignment: (id: number, status: string) =>
    req<Assignment>(`/api/assignments/${id}/`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),
  fleetOptimize: (solver: "mip" | "hungarian" = "mip") =>
    req<{
      solver: string;
      objective_value: number;
      assignments: { truck_id: number; load_id: number; score: number }[];
      constraints_summary: string[];
      baseline_comparison: {
        hungarian_objective: number;
        matches: boolean;
        reason: string;
      };
      locked_assignments: { truck_id: number; load_id: number }[];
    }>(`/api/fleet/optimize/?solver=${solver}`, { method: "POST" }),
  analytics: () =>
    req<{
      revenue_by_truck: { truck_id: number; revenue_usd: number }[];
      acceptance_rate: number;
      avg_deadhead_miles: number;
      avg_score_all: number;
      avg_score_accepted: number;
      assignment_count: number;
      delivered_count: number;
    }>("/api/analytics/summary/"),
};

export { API_BASE, ApiError };
