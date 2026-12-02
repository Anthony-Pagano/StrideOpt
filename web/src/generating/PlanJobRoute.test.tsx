import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it } from "vitest";
import { apiBaseUrl } from "../api/client";
import type { Profile } from "../api/types";
import { createHandlers } from "../mocks/handlers";
import { mockServer } from "../mocks/server";
import type { WizardData } from "../onboarding/state";
import { renderApp } from "../test/render";
import { GeneratingScreen } from "./GeneratingScreen";

const BASE = apiBaseUrl();

let clock = 0;

beforeEach(() => {
  clock = 1_000_000;
  mockServer.use(...createHandlers({ baseUrl: BASE, now: () => clock }));
});

function profile(goalSeconds: number): Profile {
  return {
    goal_event_id: "synthetic-703",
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

async function createJob(goalSeconds: number): Promise<string> {
  const res = await fetch(`${BASE}/api/plans`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(profile(goalSeconds)),
  });
  const body = (await res.json()) as { job_id: string };
  return body.job_id;
}

function completeWizard(goalSeconds: number): WizardData {
  return {
    goal: { eventId: "synthetic-703", goalSeconds },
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
      await screen.findByText("Generating your plan…", {}, { timeout: 3000 }),
    ).toBeInTheDocument();

    clock += 5000;
    expect(
      await screen.findByRole("heading", { name: "Your plan" }, { timeout: 3000 }),
    ).toHaveFocus();
  });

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

  it("Cancel links back to the review step", async () => {
    const id = await createJob(25200);
    renderApp(`/plans/${id}`);
    const link = await screen.findByRole("link", { name: "Cancel" });
    expect(link).toHaveAttribute("href", "/setup/review");
  });

  it("renders the day child route under a finished plan", async () => {
    const id = await createJob(25200);
    clock += 7000;
    renderApp(`/plans/${id}/days/2027-01-05`);
    expect(await screen.findByRole("heading", { name: "Your plan" })).toBeInTheDocument();
    expect(
      await screen.findByRole("dialog", { name: "Threshold intervals" }),
    ).toBeInTheDocument();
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
