import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { POLL_MS, isStale, lastSeenLabel, startPolling } from "./tracking";

// A stand-in for document: an EventTarget with a visibilityState we can flip.
function fakeDoc(state: DocumentVisibilityState = "visible") {
  return Object.assign(new EventTarget(), { visibilityState: state }) as unknown as Document;
}

function setVisibility(doc: Document, state: DocumentVisibilityState) {
  Object.assign(doc, { visibilityState: state });
  doc.dispatchEvent(new Event("visibilitychange"));
}

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
});

describe("startPolling", () => {
  it("runs at once and then every 10 seconds while visible", () => {
    const run = vi.fn();
    const stop = startPolling(run, POLL_MS, fakeDoc("visible"));
    expect(run).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(POLL_MS * 3);
    expect(run).toHaveBeenCalledTimes(4);
    stop();
  });

  it("stops while the tab is hidden and resumes with an immediate run when visible again", () => {
    const run = vi.fn();
    const doc = fakeDoc("visible");
    const stop = startPolling(run, POLL_MS, doc);
    setVisibility(doc, "hidden");
    const callsWhenHidden = run.mock.calls.length;
    vi.advanceTimersByTime(POLL_MS * 5);
    expect(run).toHaveBeenCalledTimes(callsWhenHidden);

    setVisibility(doc, "visible");
    expect(run).toHaveBeenCalledTimes(callsWhenHidden + 1);
    vi.advanceTimersByTime(POLL_MS);
    expect(run).toHaveBeenCalledTimes(callsWhenHidden + 2);
    stop();
  });

  it("does not start at all when the page opens hidden", () => {
    const run = vi.fn();
    const stop = startPolling(run, POLL_MS, fakeDoc("hidden"));
    vi.advanceTimersByTime(POLL_MS * 3);
    expect(run).not.toHaveBeenCalled();
    stop();
  });

  it("stop() ends polling and the visibility listener", () => {
    const run = vi.fn();
    const doc = fakeDoc("visible");
    const stop = startPolling(run, POLL_MS, doc);
    stop();
    const calls = run.mock.calls.length;
    vi.advanceTimersByTime(POLL_MS * 3);
    setVisibility(doc, "visible");
    expect(run).toHaveBeenCalledTimes(calls);
  });
});

describe("stale marking", () => {
  const now = Date.parse("2027-01-01T12:00:00Z");

  it("is fresh at exactly five minutes and stale after", () => {
    expect(isStale("2027-01-01T11:55:00Z", now)).toBe(false);
    expect(isStale("2027-01-01T11:54:59Z", now)).toBe(true);
  });

  it("labels the age in minutes", () => {
    expect(lastSeenLabel(12 * 60 + 5)).toBe("last seen 12 minutes ago");
    expect(lastSeenLabel(60)).toBe("last seen 1 minute ago");
    expect(lastSeenLabel(20)).toBe("last seen just now");
  });
});
