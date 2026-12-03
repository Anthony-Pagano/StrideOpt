import { QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it } from "vitest";
import { createHandlers } from "../mocks/handlers";
import { MOCK_EVENTS } from "../mocks/data";
import { mockServer } from "../mocks/server";
import { NEXT_POLL_TIMEOUT_MS, POLLING_TEST_TIMEOUT_MS } from "../test/polling";
import { ApiError, apiBaseUrl } from "./client";
import {
  createQueryClient,
  useAllEvents,
  useCreatePlan,
  useEvents,
  usePlanJob,
  useStrata,
} from "./queries";
import type { Profile } from "./types";

const BASE = apiBaseUrl();

function makeWrapper(): (props: { children: ReactNode }) => ReactNode {
  const client = createQueryClient();
  client.setDefaultOptions({ queries: { retry: false }, mutations: { retry: false } });
  return function Wrapper({ children }) {
    return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  };
}

function profile(goalSeconds: number): Profile {
  return {
    goal_event_id: "ironman_70_3",
    goal_time_seconds: goalSeconds,
    block_start_date: "2027-01-04",
    race_date: "2027-04-25",
    weekly_hours_ceiling: 10,
    gender: "female",
    age_group: "35-39",
    benchmarks: {
      bike: { ftp_watts: 250, twenty_min_power_watts: null },
      run: { five_k_seconds: 1260, ten_k_seconds: null },
      swim: { css_400_seconds: 400, css_200_seconds: 190 },
    },
    recent_weekly_hours: { swim: 1.5, bike: 4, run: 3 },
  };
}

let clock = 0;

beforeEach(() => {
  clock = 1_000_000;
  mockServer.use(...createHandlers({ baseUrl: BASE, now: () => clock }));
});

async function createJob(goalSeconds = 10_800): Promise<string> {
  const res = await fetch(`${BASE}/api/plans`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(profile(goalSeconds)),
  });
  const body = (await res.json()) as { job_id: string };
  return body.job_id;
}

describe("createQueryClient", () => {
  it("does not retry 4xx ApiErrors but retries others up to twice", () => {
    const retry = createQueryClient().getDefaultOptions().queries?.retry;
    expect(typeof retry).toBe("function");
    if (typeof retry !== "function") return;
    expect(retry(0, new ApiError("nope", 404))).toBe(false);
    expect(retry(0, new ApiError("bad", 422))).toBe(false);
    expect(retry(0, new ApiError("boom", 500))).toBe(true);
    expect(retry(1, new ApiError("net", null))).toBe(true);
    expect(retry(2, new ApiError("net", null))).toBe(false);
  });
});

describe("queries", () => {
  it("useEvents returns the mock's default list, the generic races", async () => {
    const { result } = renderHook(() => useEvents(), { wrapper: makeWrapper() });
    await waitFor(() => {
      expect(result.current.isSuccess).toBe(true);
    });
    expect(result.current.data).toEqual(MOCK_EVENTS.filter((e) => e.generic));
  });

  it("useAllEvents returns every mock event, generic first", async () => {
    const { result } = renderHook(() => useAllEvents(), { wrapper: makeWrapper() });
    await waitFor(() => {
      expect(result.current.isSuccess).toBe(true);
    });
    expect(result.current.data).toEqual(MOCK_EVENTS);
  });

  it("useStrata stays idle without an id", () => {
    const { result } = renderHook(() => useStrata(undefined), { wrapper: makeWrapper() });
    expect(result.current.fetchStatus).toBe("idle");
    expect(result.current.data).toBeUndefined();
  });

  it("useStrata loads once an id is given", async () => {
    const { result } = renderHook(() => useStrata("ironman_70_3"), { wrapper: makeWrapper() });
    await waitFor(() => {
      expect(result.current.isSuccess).toBe(true);
    });
  });

  it("usePlanJob polls until done", async () => {
    const jobId = await createJob();
    const { result } = renderHook(() => usePlanJob(jobId), { wrapper: makeWrapper() });
    await waitFor(() => {
      expect(result.current.data?.status).toBe("queued");
    });
    clock += 1000;
    await waitFor(
      () => {
        expect(result.current.data?.status).toBe("running");
      },
      { timeout: NEXT_POLL_TIMEOUT_MS },
    );
    clock += 6000;
    await waitFor(
      () => {
        expect(result.current.data?.status).toBe("done");
      },
      { timeout: NEXT_POLL_TIMEOUT_MS },
    );
    expect(result.current.data?.result).not.toBeNull();
  }, POLLING_TEST_TIMEOUT_MS);

  it("usePlanJob stops polling on 404 and exposes the plan-not-found message", async () => {
    let calls = 0;
    mockServer.use(
      http.get(`${BASE}/api/plans/:jobId`, () => {
        calls += 1;
        return HttpResponse.json({ detail: "unknown job" }, { status: 404 });
      }),
    );
    const { result } = renderHook(() => usePlanJob("missing"), { wrapper: makeWrapper() });
    await waitFor(() => {
      expect(result.current.error).toBeInstanceOf(ApiError);
    });
    expect(result.current.error?.message).toBe("This plan doesn't exist or has expired.");
    await new Promise((r) => setTimeout(r, 1500));
    expect(calls).toBe(1);
  });

  it("usePlanJob keeps polling after a network error", async () => {
    const jobId = await createJob();
    mockServer.use(
      http.get(`${BASE}/api/plans/:jobId`, () => HttpResponse.error(), { once: true }),
    );
    const { result } = renderHook(() => usePlanJob(jobId), { wrapper: makeWrapper() });
    await waitFor(() => {
      expect(result.current.error).toBeInstanceOf(ApiError);
    });
    expect(result.current.error).toMatchObject({ status: null });
    await waitFor(
      () => {
        expect(result.current.data?.status).toBe("queued");
      },
      { timeout: NEXT_POLL_TIMEOUT_MS },
    );
  }, POLLING_TEST_TIMEOUT_MS);

  it.each([
    ["done", 10_800],
    ["failed", 10_802],
  ] as const)("usePlanJob stops polling once the job is %s", async (final, goal) => {
    const jobId = await createJob(goal);
    let gets = 0;
    mockServer.use(
      http.get(`${BASE}/api/plans/:jobId`, () => {
        gets += 1;
        return undefined;
      }),
    );
    clock += 7000;
    const { result } = renderHook(() => usePlanJob(jobId), { wrapper: makeWrapper() });
    await waitFor(() => {
      expect(result.current.data?.status).toBe(final);
    });
    const seen = gets;
    await new Promise((r) => setTimeout(r, 1200));
    expect(gets).toBe(seen);
  });

  it("useCreatePlan returns a job id", async () => {
    const { result } = renderHook(() => useCreatePlan(), { wrapper: makeWrapper() });
    result.current.mutate(profile(10_800));
    await waitFor(() => {
      expect(result.current.isSuccess).toBe(true);
    });
    expect(result.current.data?.job_id).toEqual(expect.any(String));
  });

  it("useCreatePlan surfaces a 422 detail as ApiError.message", async () => {
    const { result } = renderHook(() => useCreatePlan(), { wrapper: makeWrapper() });
    result.current.mutate(profile(10_803));
    await waitFor(() => {
      expect(result.current.isError).toBe(true);
    });
    expect(result.current.error).toBeInstanceOf(ApiError);
    expect(result.current.error?.message).toBe("goal_time_seconds: mock validation error");
  });
});
