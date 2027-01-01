// Pure helpers for live truck positions. No React here, so they are easy to test.

export const POLL_MS = 10_000;
export const STALE_MS = 5 * 60 * 1000;

// A fix older than five minutes is shown as "last seen", not as live.
export function isStale(recordedAt: string, now: number): boolean {
  return now - Date.parse(recordedAt) > STALE_MS;
}

export function lastSeenLabel(ageSeconds: number): string {
  const minutes = Math.floor(ageSeconds / 60);
  if (minutes < 1) return "last seen just now";
  return `last seen ${minutes} minute${minutes === 1 ? "" : "s"} ago`;
}

// Calls run now and then every intervalMs, but only while the tab is visible.
// Returns a function that stops polling and removes the listener.
export function startPolling(
  run: () => void,
  intervalMs: number,
  doc: Document = document,
): () => void {
  let timer: ReturnType<typeof setInterval> | undefined;
  const start = () => {
    if (timer !== undefined) return;
    run();
    timer = setInterval(run, intervalMs);
  };
  const stop = () => {
    if (timer === undefined) return;
    clearInterval(timer);
    timer = undefined;
  };
  const onVisibility = () => (doc.visibilityState === "hidden" ? stop() : start());
  doc.addEventListener("visibilitychange", onVisibility);
  onVisibility();
  return () => {
    stop();
    doc.removeEventListener("visibilitychange", onVisibility);
  };
}
