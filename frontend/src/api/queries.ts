// The one data layer: every server read is a query here, and every booking
// change goes through refreshBookings so no screen shows stale state.
import { QueryClient, useInfiniteQuery, useQueries, useQuery } from "@tanstack/react-query";
import { api, ApiError } from "./client";
import type { Load } from "./client";

// Retry what can succeed on a second try: no network, or a server error.
function retry(failures: number, e: unknown): boolean {
  return failures < 2 && e instanceof ApiError && (e.status === 0 || e.status >= 500);
}

export const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 30_000, retry } },
});

export const useTrucks = () => useQuery({ queryKey: ["trucks"], queryFn: api.trucks });
export const useAssignments = () =>
  useQuery({ queryKey: ["assignments"], queryFn: api.assignments });
export const useAnalytics = () => useQuery({ queryKey: ["analytics"], queryFn: api.analytics });
export const useCompliance = () => useQuery({ queryKey: ["compliance"], queryFn: api.compliance });

// Ranking runs only after the dispatcher asks for it, then stays cached per truck.
export function useRank(truckId: number | undefined, enabled: boolean) {
  return useInfiniteQuery({
    queryKey: ["rank", truckId],
    queryFn: ({ pageParam }) => api.rank(truckId!, pageParam),
    initialPageParam: 0,
    getNextPageParam: (last) => last.next_offset ?? undefined,
    enabled: enabled && truckId !== undefined,
    staleTime: Infinity,
    gcTime: Infinity,
  });
}

// Loads by id, for screens that only know the number (board, map, plan).
export function useLoads(ids: number[]): Map<number, Load> {
  const results = useQueries({
    queries: [...new Set(ids)].map((id) => ({
      queryKey: ["load", id],
      queryFn: () => api.load(id),
      staleTime: Infinity,
    })),
  });
  return new Map(results.flatMap((r) => (r.data ? [[r.data.id, r.data] as const] : [])));
}

// After an offer or a status step (including a lost race).
export function refreshBookings() {
  queryClient.removeQueries({ queryKey: ["fleet-plan"] });
  return Promise.all(
    ["assignments", "analytics", "rank", "tracking"].map((key) =>
      queryClient.invalidateQueries({ queryKey: [key] }),
    ),
  );
}

export const explainKey = (scoreRunId: number, loadId: number) => ["explain", scoreRunId, loadId];
