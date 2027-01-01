import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, logout } from "./client";

const API = "http://127.0.0.1:8000";

type Handler = (url: string, init: RequestInit) => Response | Promise<Response>;

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function mockFetch(handler: Handler) {
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) =>
    handler(String(input), init ?? {}),
  );
  vi.stubGlobal("fetch", fn);
  return fn;
}

function authOf(init: RequestInit): string {
  return (init.headers as Record<string, string>).Authorization ?? "";
}

function refreshCalls(fn: ReturnType<typeof mockFetch>) {
  return fn.mock.calls.filter(([url]) => String(url).endsWith("/api/auth/token/refresh/"));
}

beforeEach(() => {
  localStorage.clear();
  localStorage.setItem("access", "old-access");
  localStorage.setItem("refresh", "refresh-1");
  vi.spyOn(console, "error").mockImplementation(() => undefined);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("expired access token", () => {
  it("refreshes once and retries the original request with the new token", async () => {
    const fetchMock = mockFetch((url, init) => {
      if (url.endsWith("/api/auth/token/refresh/")) {
        return json({ access: "new-access", refresh: "refresh-2" });
      }
      return authOf(init) === "Bearer new-access" ? json([]) : json({ detail: "expired" }, 401);
    });

    await expect(api.trucks()).resolves.toEqual([]);

    expect(refreshCalls(fetchMock)).toHaveLength(1);
    expect(localStorage.getItem("access")).toBe("new-access");
    expect(localStorage.getItem("refresh")).toBe("refresh-2");
  });

  it("does not loop: a second 401 after refresh is returned as an error", async () => {
    const fetchMock = mockFetch((url) => {
      if (url.endsWith("/api/auth/token/refresh/")) {
        return json({ access: "new-access", refresh: "refresh-2" });
      }
      return json({ detail: "nope" }, 401);
    });

    await expect(api.trucks()).rejects.toBeInstanceOf(ApiError);
    expect(refreshCalls(fetchMock)).toHaveLength(1);
  });
});

describe("parallel requests", () => {
  it("sends exactly one refresh when several requests get 401 together", async () => {
    const fetchMock = mockFetch(async (url, init) => {
      if (url.endsWith("/api/auth/token/refresh/")) {
        await new Promise((r) => setTimeout(r, 20));
        return json({ access: "new-access", refresh: "refresh-2" });
      }
      return authOf(init) === "Bearer new-access" ? json([]) : json({ detail: "expired" }, 401);
    });

    const results = await Promise.all([api.trucks(), api.trucks(), api.assignments()]);

    expect(results).toEqual([[], [], []]);
    expect(refreshCalls(fetchMock)).toHaveLength(1);
  });
});

describe("expired refresh token", () => {
  it("clears the session and sends the user to the login page", async () => {
    const replace = vi.fn();
    vi.stubGlobal("location", { ...window.location, replace });
    mockFetch((url) => {
      if (url.endsWith("/api/auth/token/refresh/")) return json({ detail: "expired" }, 401);
      return json({ detail: "expired" }, 401);
    });

    await expect(api.trucks()).rejects.toMatchObject({ status: 401 });

    expect(localStorage.getItem("access")).toBeNull();
    expect(localStorage.getItem("refresh")).toBeNull();
    expect(replace).toHaveBeenCalledWith("/login?expired=1");
  });

  it("uses a newer token from another tab instead of logging out", async () => {
    const replace = vi.fn();
    vi.stubGlobal("location", { ...window.location, replace });
    mockFetch((url, init) => {
      if (url.endsWith("/api/auth/token/refresh/")) {
        // Another tab rotated the pair while this one was refreshing.
        localStorage.setItem("access", "tab-b-access");
        localStorage.setItem("refresh", "tab-b-refresh");
        return json({ detail: "blacklisted" }, 401);
      }
      return authOf(init) === "Bearer tab-b-access" ? json([]) : json({}, 401);
    });

    await expect(api.trucks()).resolves.toEqual([]);
    expect(localStorage.getItem("refresh")).toBe("tab-b-refresh");
    expect(replace).not.toHaveBeenCalled();
  });

  it("keeps the session when the refresh call fails with a 5xx", async () => {
    const replace = vi.fn();
    vi.stubGlobal("location", { ...window.location, replace });
    mockFetch((url) => {
      if (url.endsWith("/api/auth/token/refresh/")) return json({}, 503);
      return json({ detail: "expired" }, 401);
    });

    await expect(api.trucks()).rejects.toMatchObject({ status: 503 });
    expect(localStorage.getItem("refresh")).toBe("refresh-1");
    expect(replace).not.toHaveBeenCalled();
  });

  it("keeps the session when the network is down during refresh", async () => {
    const replace = vi.fn();
    vi.stubGlobal("location", { ...window.location, replace });
    mockFetch((url) => {
      if (url.endsWith("/api/auth/token/refresh/")) throw new TypeError("Failed to fetch");
      return json({ detail: "expired" }, 401);
    });

    await expect(api.trucks()).rejects.toMatchObject({ status: 0 });
    expect(localStorage.getItem("refresh")).toBe("refresh-1");
    expect(replace).not.toHaveBeenCalled();
  });
});

describe("logout", () => {
  it("clears local tokens and blacklists the refresh token on the server", async () => {
    const fetchMock = mockFetch(() => new Response(null, { status: 204 }));

    await logout();

    expect(localStorage.getItem("access")).toBeNull();
    expect(localStorage.getItem("refresh")).toBeNull();
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toBe(`${API}/api/auth/logout/`);
    expect(JSON.parse(String(init?.body))).toEqual({ refresh: "refresh-1" });
  });
});
