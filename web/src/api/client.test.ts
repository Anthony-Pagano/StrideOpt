import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SAMPLE_PLAN } from "../test/samplePlans";
import {
  ApiError,
  apiBaseUrl,
  apiFetch,
  downloadExport,
  downloadPlanExport,
  PLANNER_UNREACHABLE,
} from "./client";

const fetchMock = vi.fn();

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

async function failure(p: Promise<unknown>): Promise<ApiError> {
  try {
    await p;
  } catch (e) {
    if (e instanceof ApiError) return e;
    throw e;
  }
  throw new Error("expected rejection");
}

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("apiBaseUrl", () => {
  it("has no trailing slash", () => {
    expect(apiBaseUrl()).not.toMatch(/\/$/);
  });
});

describe("apiFetch", () => {
  it("returns parsed JSON on 200", async () => {
    fetchMock.mockResolvedValue(json({ ok: 1 }));
    await expect(apiFetch<{ ok: number }>("/api/x")).resolves.toEqual({ ok: 1 });
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe(`${apiBaseUrl()}/api/x`);
    expect(new Headers(init.headers).get("Accept")).toBe("application/json");
    expect(new Headers(init.headers).get("Content-Type")).toBeNull();
  });
  it("sends Content-Type only with a body", async () => {
    fetchMock.mockResolvedValue(json({}));
    await apiFetch("/api/x", { method: "POST", body: "{}" });
    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(new Headers(init.headers).get("Content-Type")).toBe("application/json");
    expect(init.method).toBe("POST");
  });
  it("returns undefined on 204", async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));
    await expect(apiFetch("/api/x", { method: "DELETE" })).resolves.toBeUndefined();
  });
  it("maps a 200 with a non-JSON body to an ApiError", async () => {
    fetchMock.mockResolvedValue(new Response("<html>proxy</html>", { status: 200 }));
    const e = await failure(apiFetch("/api/x"));
    expect(e.message).toBe("Unexpected response from the server (HTTP 200).");
    expect(e.status).toBe(200);
  });
  it("uses a string detail as the message", async () => {
    fetchMock.mockResolvedValue(json({ detail: "weekly_hours_ceiling: too low" }, 422));
    const e = await failure(apiFetch("/api/x"));
    expect(e.message).toBe("weekly_hours_ceiling: too low");
    expect(e.status).toBe(422);
  });
  it("keeps a cap refusal's field, and only a known one", async () => {
    fetchMock.mockResolvedValueOnce(
      json({ detail: "blocks longer than 24 weeks are not available", field: "block_weeks" }, 422),
    );
    expect((await failure(apiFetch("/api/x"))).field).toBe("block_weeks");
    fetchMock.mockResolvedValueOnce(json({ detail: "too much", field: "weekly_hours" }, 422));
    expect((await failure(apiFetch("/api/x"))).field).toBe("weekly_hours");
    fetchMock.mockResolvedValueOnce(json({ detail: "too much", field: "elsewhere" }, 422));
    expect((await failure(apiFetch("/api/x"))).field).toBeUndefined();
    fetchMock.mockResolvedValueOnce(json({ detail: "goal_time_seconds: too fast" }, 422));
    expect((await failure(apiFetch("/api/x"))).field).toBeUndefined();
  });
  it("uses notFoundMessage on 404", async () => {
    fetchMock.mockResolvedValue(json({ detail: "Not Found" }, 404));
    const e = await failure(
      apiFetch("/api/x", { notFoundMessage: "This plan doesn't exist or has expired." }),
    );
    expect(e.message).toBe("This plan doesn't exist or has expired.");
    expect(e.status).toBe(404);
  });
  it("maps 500 to the server-problem message", async () => {
    fetchMock.mockResolvedValue(json({ detail: "internal server error" }, 500));
    const e = await failure(apiFetch("/api/x"));
    expect(e.message).toBe("The server had a problem. Please try again.");
  });
  it("maps a fetch rejection to the can't-reach message (jobs mode: a local API)", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
    const e = await failure(apiFetch("/api/x"));
    expect(e.status).toBeNull();
    expect(e.message).toBe(`Can't reach the StrideOpt API at ${apiBaseUrl()}. Is it running?`);
  });
  it("in sync mode, maps a fetch rejection to a message for the live site's visitors", async () => {
    // A 429 from Vercel's firewall carries no CORS headers, so the browser reports it as a
    // network error: the message names the rate limit as a possible cause.
    vi.stubEnv("VITE_API_MODE", "sync");
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
    const e = await failure(apiFetch("/api/plans/run", { method: "POST", body: "{}" }));
    expect(e.status).toBeNull();
    expect(e.message).toBe(PLANNER_UNREACHABLE);
    expect(e.message).toBe(
      "Couldn't reach the planner. It may be busy, or too many plans were requested from your " +
        "connection recently (the limit resets within 10 minutes). Please try again shortly.",
    );
  });
  it("maps a non-JSON or detail-less error to the HTTP n message", async () => {
    fetchMock.mockResolvedValueOnce(new Response("<html>", { status: 502 }));
    expect((await failure(apiFetch("/api/x"))).message).toBe(
      "Unexpected response from the server (HTTP 502).",
    );
    fetchMock.mockResolvedValueOnce(json({ detail: [{ msg: "x" }] }, 422));
    expect((await failure(apiFetch("/api/x"))).message).toBe(
      "Unexpected response from the server (HTTP 422).",
    );
  });
});

describe("rate limiting", () => {
  it.each([
    ["a non-JSON body", () => new Response("<html>Too Many Requests</html>", { status: 429 })],
    ["a JSON detail", () => json({ detail: "slow down" }, 429)],
  ])("any 429 (%s) says when the limit resets", async (_name, reply) => {
    fetchMock.mockResolvedValue(reply());
    const e = await failure(apiFetch("/api/plans/run", { method: "POST", body: "{}" }));
    expect(e.status).toBe(429);
    expect(e.message).toBe(
      "Too many plans have been requested from your connection recently. The limit resets " +
        "within 10 minutes; please try again then.",
    );
  });
});

describe("downloadExport", () => {
  it("saves strideopt-plan-{id}.csv", async () => {
    fetchMock.mockResolvedValue(new Response("a,b", { status: 200 }));
    const create = vi.fn().mockReturnValue("blob:fake");
    const revoke = vi.fn();
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: create, revokeObjectURL: revoke }));
    const clicked: HTMLAnchorElement[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      clicked.push(this);
    });
    await downloadExport("abc 1", "csv");
    expect(fetchMock.mock.calls[0]?.[0]).toBe(`${apiBaseUrl()}/api/plans/abc%201/export.csv`);
    expect(clicked).toHaveLength(1);
    expect(clicked[0]?.download).toBe("strideopt-plan-abc 1.csv");
    expect(clicked[0]?.href).toBe("blob:fake");
    expect(revoke).toHaveBeenCalledWith("blob:fake");
  });
  it("surfaces 409 detail as ApiError", async () => {
    fetchMock.mockResolvedValue(json({ detail: "Plan has no schedule yet." }, 409));
    const e = await failure(downloadExport("abc", "ics"));
    expect(e.message).toBe("Plan has no schedule yet.");
    expect(e.status).toBe(409);
  });
  it("uses the expired message on 404", async () => {
    fetchMock.mockResolvedValue(json({ detail: "Not Found" }, 404));
    const e = await failure(downloadExport("abc", "csv"));
    expect(e.message).toBe("This plan doesn't exist or has expired.");
  });
});

describe("downloadPlanExport", () => {
  function captureClicks(): HTMLAnchorElement[] {
    vi.stubGlobal(
      "URL",
      Object.assign(URL, { createObjectURL: vi.fn(() => "blob:fake"), revokeObjectURL: vi.fn() }),
    );
    const clicked: HTMLAnchorElement[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      clicked.push(this);
    });
    return clicked;
  }

  it.each(["csv", "ics"] as const)(
    "posts the plan to /api/exports/plan.%s and saves strideopt-plan-{id}.%s",
    async (kind) => {
      fetchMock.mockResolvedValue(new Response("file", { status: 200 }));
      const clicked = captureClicks();
      await downloadPlanExport("p1", SAMPLE_PLAN, kind);
      const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
      expect(url).toBe(`${apiBaseUrl()}/api/exports/plan.${kind}`);
      expect(init.method).toBe("POST");
      expect(new Headers(init.headers).get("Content-Type")).toBe("application/json");
      expect(JSON.parse(init.body as string)).toEqual(SAMPLE_PLAN);
      expect(clicked.map((a) => a.download)).toEqual([`strideopt-plan-p1.${kind}`]);
    },
  );

  it("surfaces the API's detail as ApiError and saves nothing", async () => {
    fetchMock.mockResolvedValue(json({ detail: "days: field required" }, 422));
    const clicked = captureClicks();
    const e = await failure(downloadPlanExport("p1", SAMPLE_PLAN, "csv"));
    expect(e.message).toBe("days: field required");
    expect(e.status).toBe(422);
    expect(clicked).toEqual([]);
  });

  it("says the API can't be reached on a network error", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
    const e = await failure(downloadPlanExport("p1", SAMPLE_PLAN, "ics"));
    expect(e.status).toBeNull();
    expect(e.message).toMatch(/Can't reach the StrideOpt API/);
  });
});
