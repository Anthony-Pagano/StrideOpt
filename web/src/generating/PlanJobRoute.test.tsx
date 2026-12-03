import { render, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { apiBaseUrl } from "../api/client";
import type { JobStatus, PlanResult, Profile } from "../api/types";
import { DEMO_PLANS, MOCK_EVENTS } from "../mocks/data";
import { SAMPLE_PLAN } from "../test/samplePlans";
import { createHandlers } from "../mocks/handlers";
import { mockServer } from "../mocks/server";
import type { WizardData } from "../onboarding/state";
import { NEXT_POLL_TIMEOUT_MS, POLLING_TEST_TIMEOUT_MS } from "../test/polling";
import { renderApp } from "../test/render";
import { GeneratingScreen } from "./GeneratingScreen";

const BASE = apiBaseUrl();

let clock = 0;

beforeEach(() => {
  clock = 1_000_000;
  mockServer.use(...createHandlers({ baseUrl: BASE, now: () => clock }));
});

afterEach(() => {
  vi.unstubAllEnvs();
});

function profile(goalSeconds: number, eventId = "ironman_70_3"): Profile {
  return {
    goal_event_id: eventId,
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

async function createJob(goalSeconds: number, eventId?: string): Promise<string> {
  const res = await fetch(`${BASE}/api/plans`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(profile(goalSeconds, eventId)),
  });
  const body = (await res.json()) as { job_id: string };
  return body.job_id;
}

function completeWizard(goalSeconds: number): WizardData {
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

describe("PlanJobRoute", () => {
  it("shows queued then running progress, then the plan heading when done", async () => {
    const id = await createJob(25200);
    renderApp(`/plans/${id}`);
    expect(screen.getByText("Loading plan…")).toBeInTheDocument();
    expect(
      await screen.findByRole("heading", { name: "Building your plan" }),
    ).toHaveFocus();
    expect(screen.getByText("Waiting to start…")).toBeInTheDocument();

    clock += 1500;
    expect(
      await screen.findByText("Generating your plan…", {}, { timeout: NEXT_POLL_TIMEOUT_MS }),
    ).toBeInTheDocument();

    clock += 5000;
    expect(
      await screen.findByRole("heading", { name: "Your plan" }, { timeout: NEXT_POLL_TIMEOUT_MS }),
    ).toHaveFocus();
  }, POLLING_TEST_TIMEOUT_MS);

  it("failed job shows the error and Try again re-posts and navigates", async () => {
    const id = await createJob(25202);
    clock += 3000;
    const { user } = renderApp(`/plans/${id}`, { wizard: completeWizard(25202) });
    expect(
      await screen.findByRole("heading", { name: "We couldn't build a plan" }),
    ).toHaveFocus();
    expect(screen.getByText("mock: no feasible schedule")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(
      await screen.findByRole("heading", { name: "Building your plan" }),
    ).toBeInTheDocument();
  });

  it("Try again without wizard data goes to /setup/goal", async () => {
    const id = await createJob(25202);
    clock += 3000;
    const { user } = renderApp(`/plans/${id}`);
    await user.click(await screen.findByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("heading", { name: "Your goal" })).toBeInTheDocument();
  });

  it("unknown job shows 'This plan doesn't exist or has expired.' and Start over", async () => {
    const { user } = renderApp("/plans/nope");
    expect(await screen.findByRole("heading", { name: "Plan not found" })).toHaveFocus();
    expect(screen.getByRole("alert")).toHaveTextContent("This plan doesn't exist or has expired.");
    await user.click(screen.getByRole("link", { name: "Start over" }));
    expect(await screen.findByRole("heading", { name: "Your goal" })).toBeInTheDocument();
  });

  it("a demo plan link opened in a fresh page shows that distance's plan", async () => {
    vi.stubEnv("VITE_USE_MOCK", "true");
    renderApp("/plans/demo-marathon");
    expect(await screen.findByRole("heading", { name: "Your plan" })).toBeInTheDocument();
    const header = screen.getByRole("heading", { level: 2 }).closest("header");
    if (!header) throw new Error("no plan header");
    expect(await within(header).findByText("Race: Marathon")).toBeVisible();
    expect(
      within(header).getByText("Sample athlete: goal 4:00:00; 10 km run in 50:00."),
    ).toBeVisible();
  });

  it("generating again for the same distance never shows the previous plan of that id", async () => {
    // A finished plan of this distance is already in the page's cache, as after a first run.
    const id = "demo-ironman_70_3";
    const { user, queryClient } = renderApp("/setup/review", { wizard: completeWizard(25200) });
    queryClient.setQueryData<JobStatus>(["plan", id], {
      job_id: id,
      goal_event_id: "ironman_70_3",
      status: "done",
      progress: 1,
      error: null,
      result: DEMO_PLANS.ironman_70_3 ?? null,
    });
    // Hold the new job's first status until the page has been looked at.
    let release = () => {};
    const held = new Promise<void>((resolve) => {
      release = resolve;
    });
    mockServer.use(
      http.get(`*/api/plans/${id}`, async () => {
        await held;
        return undefined; // fall through to the mock's own handler
      }),
    );
    await user.click(await screen.findByRole("button", { name: "Generate plan" }));
    expect(await screen.findByText("Loading plan…")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Your plan" })).not.toBeInTheDocument();
    release();
    expect(
      await screen.findByRole("heading", { name: "Building your plan" }),
    ).toBeInTheDocument();
  });

  it("Cancel links back to the review step", async () => {
    const id = await createJob(25200);
    renderApp(`/plans/${id}`);
    const link = await screen.findByRole("link", { name: "Cancel" });
    expect(link).toHaveAttribute("href", "/setup/review");
  });

  it("renders the day child route under a finished plan", async () => {
    const workout = DEMO_PLANS.ironman_70_3?.days.find((d) => d.sport !== "rest");
    if (!workout) throw new Error("the precomputed 70.3 plan has no workout");
    const id = await createJob(25200);
    clock += 7000;
    renderApp(`/plans/${id}/days/${workout.date}`);
    expect(await screen.findByRole("heading", { name: "Your plan" })).toBeInTheDocument();
    expect(await screen.findByRole("dialog", { name: workout.name })).toBeInTheDocument();
  });
});

describe("the race and its field on the plan page", () => {
  const SYNTHETIC =
    "Compared against a synthetic field of finishers, not real race results.";
  const NOT_RECORDED = "The field this plan was compared against was not recorded.";

  async function finishedPlan(eventId?: string): Promise<string> {
    const id = await createJob(25200, eventId);
    clock += 7000;
    return id;
  }

  async function planHeader(): Promise<HTMLElement> {
    await screen.findByRole("heading", { name: "Your plan" });
    const header = screen.getByRole("heading", { level: 2 }).closest("header");
    if (!header) throw new Error("no plan header");
    return header;
  }

  function assumptions(): HTMLElement {
    const details = screen.getByText("Model assumptions", { exact: true }).closest("details");
    if (!details) throw new Error("no assumptions section");
    return details;
  }

  /** The plan's job status, served as stored, with the given result. */
  function serveDoneJob(id: string, result: PlanResult): void {
    mockServer.use(
      http.get(`*/api/plans/${id}`, () =>
        HttpResponse.json({
          job_id: id,
          goal_event_id: "ironman_70_3",
          status: "done",
          progress: 1,
          error: null,
          result,
        }),
      ),
    );
  }

  it("states the race and its field under the headline after generating from the review step", async () => {
    const { user } = renderApp("/setup/review", { wizard: completeWizard(25200) });
    await user.click(await screen.findByRole("button", { name: "Generate plan" }));
    await screen.findByRole("heading", { name: "Building your plan" });
    clock += 7000;
    await screen.findByRole("heading", { name: "Your plan" }, { timeout: NEXT_POLL_TIMEOUT_MS });
    const header = await planHeader();
    expect(await within(header).findByText("Race: 70.3 triathlon")).toBeVisible();
    expect(within(header).getByText(SYNTHETIC)).toBeVisible();
    expect(within(assumptions()).getByText(SYNTHETIC)).toBeInTheDocument();
  }, POLLING_TEST_TIMEOUT_MS);

  it("a plan opened directly shows its race and field without opening anything", async () => {
    const id = await finishedPlan();
    renderApp(`/plans/${id}`);
    const header = await planHeader();
    const race = await within(header).findByText("Race: 70.3 triathlon");
    const field = within(header).getByText(SYNTHETIC);
    for (const el of [race, field]) {
      expect(el).toBeVisible();
      expect(el.closest("details")).toBeNull();
    }
    expect(assumptions()).not.toHaveAttribute("open");
  });

  it("names a specific race, which only ?all=true lists", async () => {
    const id = await finishedPlan("synthetic-703");
    renderApp(`/plans/${id}`);
    const header = await planHeader();
    expect(
      await within(header).findByText("Race: Synthetic 70.3 (not a real race)"),
    ).toBeInTheDocument();
    expect(within(header).getByText(SYNTHETIC)).toBeInTheDocument();
  });

  it("states the field recorded with the plan, not the events list's current one", async () => {
    // A real ingest after the plan was made: the list now describes a real field.
    const id = await finishedPlan();
    mockServer.use(
      http.get("*/api/events", () =>
        HttpResponse.json(
          MOCK_EVENTS.map((e) => ({
            ...e,
            field_source: "Example results archive",
            field_synthetic: false,
            field_races: 13,
            field_years: "2015,2016",
          })),
        ),
      ),
    );
    const { queryClient } = renderApp(`/plans/${id}`);
    const header = await planHeader();
    await waitFor(() => {
      expect(queryClient.getQueryState(["events", "all"])?.status).toBe("success");
    });
    expect(within(header).getByText(SYNTHETIC)).toBeVisible();
    expect(screen.queryByText(/13 races/)).not.toBeInTheDocument();
  });

  it("states a recorded real field while the events list says synthetic", async () => {
    const id = await finishedPlan();
    serveDoneJob(id, {
      ...SAMPLE_PLAN,
      field: { source: "Archive", synthetic: false, pooled: false, races: 1, years: "2019" },
    });
    renderApp(`/plans/${id}`);
    const header = await planHeader();
    expect(
      within(header).getByText("Compared against results from 1 race (2019). Source: Archive."),
    ).toBeVisible();
    expect(screen.queryByText(SYNTHETIC)).not.toBeInTheDocument();
  });

  it("says the field was not recorded for a plan stored before plans recorded it", async () => {
    const id = await finishedPlan();
    const old: PlanResult = { ...SAMPLE_PLAN };
    delete old.field; // as the API serves a result stored before this change (field null or absent)
    serveDoneJob(id, old);
    const { queryClient } = renderApp(`/plans/${id}`);
    const header = await planHeader();
    await waitFor(() => {
      expect(queryClient.getQueryState(["events", "all"])?.status).toBe("success");
    });
    expect(within(header).getByText(NOT_RECORDED)).toBeVisible();
    expect(screen.queryByText(SYNTHETIC)).not.toBeInTheDocument();
    serveDoneJob(id, { ...SAMPLE_PLAN, field: null });
    await queryClient.invalidateQueries();
    expect(await within(await planHeader()).findByText(NOT_RECORDED)).toBeVisible();
  });

  it("in mock mode names the sample athlete of the race's precomputed plan", async () => {
    vi.stubEnv("VITE_USE_MOCK", "true");
    const id = await finishedPlan("synthetic-marathon");
    renderApp(`/plans/${id}`);
    const header = await planHeader();
    expect(
      within(header).getByText(/^Demo: the optimiser's plan for a sample athlete/),
    ).toBeVisible();
    expect(
      await within(header).findByText("Sample athlete: goal 4:00:00; 10 km run in 50:00."),
    ).toBeVisible();
    expect(within(header).getByText("Race: Synthetic Marathon (not a real race)")).toBeVisible();
  });

  it("names the race by its id, and still states the field, when the events list fails", async () => {
    const id = await finishedPlan();
    mockServer.use(http.get("*/api/events", () => HttpResponse.error()));
    renderApp(`/plans/${id}`);
    const header = await planHeader();
    expect(await within(header).findByText("Race: ironman_70_3")).toBeInTheDocument();
    expect(within(header).getByText(SYNTHETIC)).toBeVisible();
  });

  it("names the race by its id, with no error, when the events list no longer has it", async () => {
    const id = await finishedPlan();
    mockServer.use(
      http.get("*/api/events", () =>
        HttpResponse.json(MOCK_EVENTS.filter((e) => e.id !== "ironman_70_3")),
      ),
    );
    renderApp(`/plans/${id}`);
    const header = await planHeader();
    expect(await within(header).findByText("Race: ironman_70_3")).toBeInTheDocument();
    expect(within(header).getByText(SYNTHETIC)).toBeVisible();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});

describe("GeneratingScreen", () => {
  function ui(status: "queued" | "running", progress: number) {
    return (
      <MemoryRouter>
        <GeneratingScreen status={status} progress={progress} />
      </MemoryRouter>
    );
  }

  it("progressbar aria-valuenow follows progress", () => {
    const { rerender } = render(ui("running", 0.456));
    const bar = screen.getByRole("progressbar", { name: "Plan generation progress" });
    expect(bar).toHaveAttribute("aria-valuemin", "0");
    expect(bar).toHaveAttribute("aria-valuemax", "100");
    expect(bar).toHaveAttribute("aria-valuenow", "46");
    expect(screen.getByText("46%")).toBeInTheDocument();
    rerender(ui("running", 0.8));
    expect(bar).toHaveAttribute("aria-valuenow", "80");
    expect(screen.getByText("80%")).toBeInTheDocument();
  });

  it("announces the progress label politely", () => {
    render(ui("running", 0.6));
    expect(screen.getByText("Generating your plan…")).toHaveAttribute("aria-live", "polite");
  });

  it("label switches to 'Refining the search…' after progress drops and stays", () => {
    const { rerender } = render(ui("running", 0.6));
    expect(screen.getByText("Generating your plan…")).toBeInTheDocument();
    rerender(ui("running", 0.1));
    expect(screen.getByText("Refining the search…")).toBeInTheDocument();
    rerender(ui("running", 0.5));
    expect(screen.getByText("Refining the search…")).toBeInTheDocument();
  });

  it("does not steal focus on progress updates", async () => {
    const { rerender } = render(ui("running", 0.2));
    const h1 = screen.getByRole("heading", { name: "Building your plan" });
    expect(h1).toHaveFocus();
    h1.blur();
    rerender(ui("running", 0.3));
    await waitFor(() => {
      expect(h1).not.toHaveFocus();
    });
  });
});
