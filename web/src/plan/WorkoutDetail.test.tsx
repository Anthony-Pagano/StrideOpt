import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it } from "vitest";
import { apiBaseUrl } from "../api/client";
import type { JobStatus } from "../api/types";
import { createHandlers } from "../mocks/handlers";
import { mockServer } from "../mocks/server";
import { renderApp } from "../test/render";
import { SAMPLE_PLAN } from "../test/samplePlans";

const BASE = apiBaseUrl();
let clock = 0;

beforeEach(() => {
  clock = 1_000_000;
  mockServer.use(...createHandlers({ baseUrl: BASE, now: () => clock }));
});

async function doneJob(): Promise<string> {
  const res = await fetch(`${BASE}/api/plans`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      goal_event_id: "ironman_70_3",
      goal_time_seconds: 25200,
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
    }),
  });
  const id = ((await res.json()) as { job_id: string }).job_id;
  // The hand-made plan, whose workouts these tests know, in place of the precomputed one.
  const done: JobStatus = {
    job_id: id,
    goal_event_id: "ironman_70_3",
    status: "done",
    progress: 1,
    error: null,
    result: SAMPLE_PLAN,
  };
  mockServer.use(http.get(`${BASE}/api/plans/${id}`, () => HttpResponse.json(done)));
  clock += 10_000;
  return id;
}

async function dayLink(id: string, date: string): Promise<HTMLElement> {
  const links = await screen.findAllByRole("link");
  const link = links.find((a) => a.getAttribute("href") === `/plans/${id}/days/${date}`);
  if (!link) throw new Error(`no link for ${date}`);
  return link;
}

describe("WorkoutDetail", () => {
  it("clicking a workout opens the dialog with segments as sent", async () => {
    const id = await doneJob();
    const { user } = renderApp(`/plans/${id}`);
    await user.click(await dayLink(id, "2027-01-05"));
    const dialog = await screen.findByRole("dialog", { name: "Threshold intervals" });
    expect(within(dialog).getByText("4:10/km")).toBeInTheDocument();
    expect(within(dialog).getAllByText("4 ×")[0]).toBeInTheDocument();
    expect(within(dialog).getByText("6:00")).toBeInTheDocument();
    expect(within(dialog).getByText("Run")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Your plan" })).toBeInTheDocument();
  });

  it("distance segments show '400 m'", async () => {
    const id = await doneJob();
    renderApp(`/plans/${id}/days/2027-01-06`);
    const dialog = await screen.findByRole("dialog", { name: "Endurance swim" });
    expect(within(dialog).getByText("400 m")).toBeInTheDocument();
    expect(within(dialog).getByText("1:50/100m")).toBeInTheDocument();
  });

  it("the scrollable segment table is a labelled, keyboard-focusable region", async () => {
    const id = await doneJob();
    renderApp(`/plans/${id}/days/2027-01-06`);
    const dialog = await screen.findByRole("dialog", { name: "Endurance swim" });
    const region = within(dialog).getByRole("region", { name: "Segments" });
    expect(region).toHaveAttribute("tabindex", "0");
    expect(within(region).getByRole("table")).toBeInTheDocument();
  });

  it("closing returns to the plan and focuses the opening day link", async () => {
    const id = await doneJob();
    const { user } = renderApp(`/plans/${id}`);
    await user.click(await dayLink(id, "2027-01-05"));
    const dialog = await screen.findByRole("dialog", { name: "Threshold intervals" });
    await user.click(within(dialog).getByRole("button", { name: "Close" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    await waitFor(() => {
      expect(document.querySelector(`a[href="/plans/${id}/days/2027-01-05"]`)).toHaveFocus();
    });
  });

  it("Esc (the native cancel event) closes and focuses the day link", async () => {
    const id = await doneJob();
    renderApp(`/plans/${id}/days/2027-01-05`);
    const dialog = await screen.findByRole("dialog", { name: "Threshold intervals" });
    const cancel = new Event("cancel", { cancelable: true });
    dialog.dispatchEvent(cancel);
    expect(cancel.defaultPrevented).toBe(true);
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    await waitFor(() => {
      expect(document.querySelector(`a[href="/plans/${id}/days/2027-01-05"]`)).toHaveFocus();
    });
  });

  it("deep link /plans/<id>/days/<date> opens the detail over the plan", async () => {
    const id = await doneJob();
    renderApp(`/plans/${id}/days/2027-01-05`);
    expect(await screen.findByRole("heading", { name: "Your plan" })).toBeInTheDocument();
    expect(await screen.findByRole("dialog", { name: "Threshold intervals" })).toBeVisible();
  });

  it("rest-day deep link shows 'No workout on this day.'", async () => {
    const id = await doneJob();
    renderApp(`/plans/${id}/days/2027-01-04`);
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("No workout on this day.")).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Close" })).toBeInTheDocument();
  });

  it("malformed date deep link shows 'No workout on this day.' and keeps the plan", async () => {
    const id = await doneJob();
    renderApp(`/plans/${id}/days/foo`);
    expect(await screen.findByRole("heading", { name: "Your plan" })).toBeInTheDocument();
    const dialog = await screen.findByRole("dialog", { name: "No workout" });
    expect(within(dialog).getByText("No workout on this day.")).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Close" })).toBeInTheDocument();
  });
});
