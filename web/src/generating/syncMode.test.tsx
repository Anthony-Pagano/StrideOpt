// Sync mode (VITE_API_MODE=sync): one POST /api/plans/run plans, the browser keeps the plan,
// and /plans/<id> shows it from there.
import { act, render, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { apiBaseUrl } from "../api/client";
import type { PlanResult, Profile } from "../api/types";
import { DEMO_PLANS } from "../mocks/data";
import { createHandlers } from "../mocks/handlers";
import { mockServer } from "../mocks/server";
import type { WizardData } from "../onboarding/state";
import { clearPlansInMemory, STORAGE_KEY, STORED_PLAN_VERSION } from "../plan/planStore";
import { NOT_SAVED_NOTICE, STORED_PLAN_NOT_FOUND } from "../plan/StoredPlanRoute";
import { renderApp } from "../test/render";
import { PlanningScreen, STILL_PLANNING_AFTER_MS } from "./PlanningScreen";

const BASE = apiBaseUrl();
const PLANNING = "Planning your block… this can take up to a minute.";
const STILL_PLANNING = "Still planning — long blocks take longer.";
const SYNTHETIC = "Compared against a synthetic field of finishers, not real race results.";
// Rendering the precomputed 70.3 plan takes a while in jsdom, more so with every test file
// running at once: each wait for the plan allows for it (the test timeout is project-wide).
const PLAN_WAIT = { timeout: 10_000 };
const TRIATHLON_PLAN = DEMO_PLANS.ironman_70_3;
if (!TRIATHLON_PLAN) throw new Error("no precomputed 70.3 plan");

beforeEach(() => {
  vi.stubEnv("VITE_API_MODE", "sync");
  mockServer.use(...createHandlers({ baseUrl: BASE }));
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
  localStorage.clear();
  clearPlansInMemory();
});

function completeWizard(goalSeconds = 25200): WizardData {
  return {
    goal: { eventId: "ironman_70_3", goalSeconds },
    dates: { start: "2027-01-04", race: "2027-04-25" },
    hours: { ceiling: 10 },
    athlete: { gender: "female", ageGroup: "35-39" },
    benchmarks: {
      bike: { kind: "ftp", watts: 250 },
      run: { kind: "5k", seconds: 1260 },
      swim: { t400: 400, t200: 190 },
    },
    recent: { swim: 1.5, bike: 4, run: 3 },
  };
}

/** Records every body posted to the run endpoint, then lets the request through. */
function recordRunRequests(): Profile[] {
  const bodies: Profile[] = [];
  mockServer.use(
    http.post("*/api/plans/run", async ({ request }) => {
      bodies.push((await request.clone().json()) as Profile);
      return undefined;
    }),
  );
  return bodies;
}

function storedIds(): string[] {
  const raw = localStorage.getItem(STORAGE_KEY);
  return raw === null ? [] : (JSON.parse(raw) as { id: string }[]).map((e) => e.id);
}

async function generate(goalSeconds?: number) {
  const app = renderApp("/setup/review", { wizard: completeWizard(goalSeconds) });
  await app.user.click(await screen.findByRole("button", { name: "Generate plan" }));
  return app;
}

async function planHeader(): Promise<HTMLElement> {
  await screen.findByRole("heading", { name: "Your plan" }, PLAN_WAIT);
  const header = screen.getByRole("heading", { level: 2 }).closest("header");
  if (!header) throw new Error("no plan header");
  return header;
}

describe("generating in sync mode", () => {
  it("posts the profile once and shows the planning screen, with no progress, until the plan", async () => {
    let release = () => {};
    const held = new Promise<void>((resolve) => {
      release = resolve;
    });
    mockServer.use(
      http.post("*/api/plans/run", async () => {
        await held;
        return undefined;
      }),
    );
    const bodies = recordRunRequests();
    await generate();
    expect(await screen.findByRole("heading", { name: "Building your plan" })).toHaveFocus();
    expect(screen.getByText(PLANNING)).toBeInTheDocument();
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
    expect(screen.queryByText(/%/)).not.toBeInTheDocument();
    expect(screen.queryByText(STILL_PLANNING)).not.toBeInTheDocument();
    release();
    expect(await screen.findByRole("heading", { name: "Your plan" }, PLAN_WAIT)).toHaveFocus();
    expect(bodies).toHaveLength(1);
    expect(bodies[0]).toMatchObject({ goal_event_id: "ironman_70_3", goal_time_seconds: 25200 });
  });

  it("stores the plan with its race and shows it at /plans/<id>", async () => {
    await generate();
    const header = await planHeader();
    expect(await within(header).findByText("Race: 70.3 triathlon")).toBeVisible();
    expect(within(header).getByText(SYNTHETIC)).toBeVisible();
    const ids = storedIds();
    expect(ids).toHaveLength(1);
    expect(screen.getByRole("heading", { name: "Your plan" }).closest("section")).toHaveAttribute(
      "data-plan-id",
      ids[0],
    );
    const [entry] = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "[]") as {
      plan: { goal_event_id: string; result: PlanResult; created_at: string };
    }[];
    expect(entry?.plan.goal_event_id).toBe("ironman_70_3");
    expect(entry?.plan.result).toEqual(TRIATHLON_PLAN);
    expect(Number.isNaN(Date.parse(entry?.plan.created_at ?? ""))).toBe(false);
  });

  it("Cancel goes back to the review form and ignores the late answer", async () => {
    let release = () => {};
    const held = new Promise<void>((resolve) => {
      release = resolve;
    });
    mockServer.use(
      http.post("*/api/plans/run", async () => {
        await held;
        return undefined;
      }),
    );
    const { user } = await generate();
    await user.click(await screen.findByRole("button", { name: "Cancel" }));
    expect(await screen.findByRole("button", { name: "Generate plan" })).toBeEnabled();
    release();
    // Give the late answer time to arrive: it changes nothing.
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(screen.getByRole("button", { name: "Generate plan" })).toBeInTheDocument();
    expect(storedIds()).toEqual([]);
  });

  it("Cancel aborts the request in flight", async () => {
    const signals: AbortSignal[] = [];
    const realFetch = globalThis.fetch;
    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = input instanceof Request ? input.url : input.toString();
      if (url.endsWith("/api/plans/run") && init?.signal) signals.push(init.signal);
      return realFetch(input, init);
    });
    mockServer.use(http.post("*/api/plans/run", () => new Promise<never>(() => {})));
    const { user } = await generate();
    await user.click(await screen.findByRole("button", { name: "Cancel" }));
    expect(signals).toHaveLength(1);
    expect(signals[0]?.aborted).toBe(true);
    expect(await screen.findByRole("button", { name: "Generate plan" })).toBeEnabled();
  });

  it("a validation 422 returns to the form with its detail, as a job request's does", async () => {
    await generate(25203);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("goal_time_seconds: mock validation error");
    expect(screen.getByText("7:00:03")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Generate plan" })).toBeEnabled();
    expect(alert.parentElement).toHaveFocus();
  });

  const BLOCK_CAP = "blocks longer than 24 weeks are not available on this deployment";
  const HOURS_CAP = "weekly hours above 20 are not available on this deployment";
  it.each([
    [{ detail: BLOCK_CAP, field: "block_weeks" }, "Training block"],
    [{ detail: HOURS_CAP, field: "weekly_hours" }, "Weekly hours"],
    // Routed by `field`, not by the sentence.
    [{ detail: "this deployment plans at most 12 weeks", field: "block_weeks" }, "Training block"],
    // Without `field`, by the sentence.
    [{ detail: HOURS_CAP }, "Weekly hours"],
  ])("the cap refusal %j is shown on the %s step", async (body, title) => {
    const message = body.detail;
    mockServer.use(http.post("*/api/plans/run", () => HttpResponse.json(body, { status: 422 })));
    await generate();
    expect(await screen.findByRole("heading", { level: 1, name: title })).toBeInTheDocument();
    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent(message);
    expect(alert.parentElement).toHaveFocus();
  });

  it.each([
    [
      "busy (503)",
      () =>
        HttpResponse.json(
          { detail: "the planner is busy; try again in a minute" },
          { status: 503 },
        ),
      "the planner is busy; try again in a minute",
    ],
    [
      "a timeout (504)",
      () => HttpResponse.json({ detail: "planning took longer than 240 s" }, { status: 504 }),
      "planning took longer than 240 s",
    ],
    ["a network error", () => HttpResponse.error(), /^Couldn't reach the planner\. It may be busy/],
    [
      "Vercel's rate limit (429, not JSON)",
      () => new HttpResponse("Too Many Requests", { status: 429 }),
      "Too many plans have been requested from your connection recently. The limit resets " +
        "within 10 minutes; please try again then.",
    ],
  ])("%s shows the failed screen; Try again re-sends the same profile", async (_name, reply, text) => {
    mockServer.use(http.post("*/api/plans/run", reply, { once: true }));
    const bodies = recordRunRequests();
    const { user } = await generate();
    expect(
      await screen.findByRole("heading", { name: "We couldn't build a plan" }),
    ).toHaveFocus();
    expect(screen.getByText(text)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("heading", { name: "Your plan" }, PLAN_WAIT)).toBeInTheDocument();
    expect(bodies).toHaveLength(2);
    expect(bodies[1]).toEqual(bodies[0]);
  });

  it("a timeout (504) also offers a way back to the answers, kept", async () => {
    mockServer.use(
      http.post(
        "*/api/plans/run",
        () => HttpResponse.json({ detail: "planning took longer than 240 s" }, { status: 504 }),
        { once: true },
      ),
    );
    const { user } = await generate();
    expect(
      await screen.findByRole("heading", { name: "We couldn't build a plan" }),
    ).toHaveFocus();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Change my answers" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Review" })).toBeInTheDocument();
    expect(screen.getByText("7:00:00")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Generate plan" })).toBeEnabled();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it.each([
    ["busy (503)", 503, "the planner is busy; try again in a minute"],
    ["a server error (500)", 500, "internal server error"],
  ])("%s offers only Try again", async (_name, status, detail) => {
    mockServer.use(
      http.post("*/api/plans/run", () => HttpResponse.json({ detail }, { status }), { once: true }),
    );
    await generate();
    expect(
      await screen.findByRole("heading", { name: "We couldn't build a plan" }),
    ).toHaveFocus();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Change my answers" })).not.toBeInTheDocument();
  });

  it("no feasible schedule (422) offers no retry, only a way back to the answers, kept", async () => {
    const { user } = await generate(25202);
    expect(
      await screen.findByRole("heading", { name: "We couldn't build a plan" }),
    ).toHaveFocus();
    expect(screen.getByText("no feasible schedule: mock")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Change my answers" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Review" })).toBeInTheDocument();
    expect(screen.getByText("7:00:02")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Generate plan" })).toBeEnabled();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("when the browser cannot store the plan, it is shown with a notice, once, under the header", async () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("full", "QuotaExceededError");
    });
    await generate();
    const header = await planHeader();
    const notices = screen.getAllByText(NOT_SAVED_NOTICE);
    expect(notices).toHaveLength(1);
    expect(header.nextElementSibling).toBe(notices[0]);
    expect(storedIds()).toEqual([]);
  });
});

describe("showing a stored plan", () => {
  async function storedPlanId(): Promise<string> {
    const { unmount } = await generate();
    await planHeader();
    unmount();
    const [id] = storedIds();
    if (id === undefined) throw new Error("no stored plan");
    return id;
  }

  it("shows the plan after a reload, with no notice", async () => {
    const id = await storedPlanId();
    renderApp(`/plans/${id}`);
    const header = await planHeader();
    expect(await within(header).findByText("Race: 70.3 triathlon")).toBeVisible();
    expect(within(header).getByText(SYNTHETIC)).toBeVisible();
    expect(screen.queryByText(NOT_SAVED_NOTICE)).not.toBeInTheDocument();
  });

  it("opens a workout's detail from its own link after a reload", async () => {
    const workout = TRIATHLON_PLAN.days.find((d) => d.sport !== "rest");
    if (!workout) throw new Error("the precomputed 70.3 plan has no workout");
    const id = await storedPlanId();
    renderApp(`/plans/${id}/days/${workout.date}`);
    expect(await screen.findByRole("heading", { name: "Your plan" }, PLAN_WAIT)).toBeInTheDocument();
    expect(
      await screen.findByRole("dialog", { name: workout.name }, PLAN_WAIT),
    ).toBeInTheDocument();
  });

  it.each([
    ["from another schema version", { schema_version: STORED_PLAN_VERSION + 1 }, {}],
    ["with a malformed result", {}, { weekly_summary: undefined }],
  ])("a stored plan %s shows Plan not found and is removed", async (_name, entryChange, resultChange) => {
    const id = await storedPlanId();
    const [good] = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "[]") as {
      plan: { result: object };
    }[];
    if (!good) throw new Error("no stored plan");
    const bad = {
      ...good,
      id: "bad",
      ...entryChange,
      plan: { ...good.plan, result: { ...good.plan.result, ...resultChange } },
    };
    localStorage.setItem(STORAGE_KEY, JSON.stringify([bad, good]));
    const { unmount } = renderApp("/plans/bad");
    expect(await screen.findByRole("heading", { name: "Plan not found" })).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent(STORED_PLAN_NOT_FOUND);
    expect(storedIds()).toEqual([id]);
    unmount();
    renderApp(`/plans/${id}`);
    expect(await within(await planHeader()).findByText("Race: 70.3 triathlon")).toBeVisible();
  });

  it("an unknown id says plans are kept only in the browser that made them", async () => {
    const { user } = renderApp("/plans/not-in-this-browser");
    expect(await screen.findByRole("heading", { name: "Plan not found" })).toHaveFocus();
    expect(screen.getByRole("alert")).toHaveTextContent(STORED_PLAN_NOT_FOUND);
    expect(STORED_PLAN_NOT_FOUND).toBe(
      "Plans are kept only in the browser that made them. Start over to make a new one.",
    );
    await user.click(screen.getByRole("link", { name: "Start over" }));
    expect(await screen.findByRole("heading", { name: "Your goal" })).toBeInTheDocument();
  });

  it("never asks the job endpoints for a plan", async () => {
    const id = await storedPlanId();
    const jobRequests: string[] = [];
    mockServer.use(
      http.get("*/api/plans/:id", ({ request }) => {
        jobRequests.push(request.url);
        return undefined;
      }),
    );
    renderApp(`/plans/${id}`);
    await planHeader();
    expect(jobRequests).toEqual([]);
  });

  it.each([
    ["Download CSV", "csv"],
    ["Download calendar (.ics)", "ics"],
  ] as const)("%s posts the stored plan and saves strideopt-plan-<id>.%s", async (label, kind) => {
    const id = await storedPlanId();
    const posted: unknown[] = [];
    mockServer.use(
      http.post(`*/api/exports/plan.${kind}`, async ({ request }) => {
        posted.push(await request.clone().json());
        return undefined;
      }),
    );
    URL.createObjectURL = vi.fn(() => "blob:x");
    URL.revokeObjectURL = vi.fn();
    const saved: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function click(
      this: HTMLAnchorElement,
    ) {
      saved.push(this.download);
    });
    const { user } = renderApp(`/plans/${id}`);
    await user.click(await screen.findByRole("button", { name: label }));
    await waitFor(() => {
      expect(saved).toEqual([`strideopt-plan-${id}.${kind}`]);
    });
    expect(posted).toEqual([TRIATHLON_PLAN]);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows no demo lines when the mock is off", async () => {
    vi.stubEnv("VITE_USE_MOCK", "false");
    const id = await storedPlanId();
    renderApp(`/plans/${id}`);
    const header = await planHeader();
    await within(header).findByText("Race: 70.3 triathlon");
    expect(within(header).queryByText(/^Demo:/)).not.toBeInTheDocument();
    expect(within(header).queryByText(/^Sample athlete:/)).not.toBeInTheDocument();
  });
});

describe("PlanningScreen", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it(`adds a second line after ${String(STILL_PLANNING_AFTER_MS / 1000)} s, and nothing else`, () => {
    vi.useFakeTimers();
    render(
      <MemoryRouter>
        <PlanningScreen onCancel={() => {}} />
      </MemoryRouter>,
    );
    expect(STILL_PLANNING_AFTER_MS).toBe(90_000);
    expect(screen.getByText(PLANNING)).toBeInTheDocument();
    act(() => {
      vi.advanceTimersByTime(STILL_PLANNING_AFTER_MS - 1);
    });
    expect(screen.queryByText(STILL_PLANNING)).not.toBeInTheDocument();
    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(screen.getByText(STILL_PLANNING)).toBeInTheDocument();
    expect(screen.getByText(PLANNING)).toBeInTheDocument();
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  });
});
