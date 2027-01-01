import { ApiError } from "./client";

// Server error text: DRF "detail", else the first field message, else a plain fallback.
export function apiMessage(e: unknown): string {
  if (!(e instanceof ApiError)) return "Something went wrong. Try again.";
  if (e.status === 0) return e.body;
  try {
    const data = JSON.parse(e.body) as Record<string, unknown>;
    const value = data.detail ?? Object.values(data)[0];
    const text = Array.isArray(value) ? value[0] : value;
    if (typeof text === "string") return text;
  } catch {
    // body is not JSON (or is a plain message)
  }
  if (e.status === 401) return e.body;
  if (e.status === 429) return "Too many requests. Wait a minute and try again.";
  return `The server could not do that (error ${e.status}). Try again.`;
}
