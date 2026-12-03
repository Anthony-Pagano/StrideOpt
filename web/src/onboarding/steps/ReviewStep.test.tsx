import { screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { MOCK_EVENTS } from "../../mocks/data";
import { mockServer } from "../../mocks/server";
import { renderApp } from "../../test/render";
import type { WizardData } from "../state";

const full: Required<WizardData> = {
  goal: { eventId: "ironman_70_3", goalSeconds: 25200 },
  dates: { start: "2027-01-04", race: "2027-04-25" },
  hours: { ceiling: 10 },
  athlete: { gender: "male", ageGroup: "30-34" },
  benchmarks: {
    bike: { kind: "ftp", watts: 250 },
    run: { kind: "5k", seconds: 1260 },
    swim: { t400: 400, t200: 190 },
  },
  recent: { swim: 1.5, bike: 4, run: 3 },
};

describe("review step", () => {
  it("review → Generate posts the profile and navigates to /plans/<id>", async () => {
    let body: unknown;
    mockServer.use(
      http.post("*/api/plans", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ job_id: "job-42" }, { status: 202 });
      }),
    );
    const { user } = renderApp("/setup/review", { wizard: full });
    await user.click(
      await screen.findByRole("button", { name: "Generate plan" }),
    );
    expect(
      await screen.findByRole("heading", { name: "Plan not found" }),
    ).toBeInTheDocument();
    expect(body).toMatchObject({
      goal_event_id: "ironman_70_3",
      recent_weekly_hours: { swim: 1.5, bike: 4, run: 3 },
    });
  });

  it("shows a summary with Edit links", async () => {
    renderApp("/setup/review", { wizard: full });
    expect(await screen.findByText("7:00:00")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Edit Your goal" }),
    ).toHaveAttribute("href", "/setup/goal");
    expect(
      screen.getByRole("link", { name: "Edit Benchmarks" }),
    ).toHaveAttribute("href", "/setup/benchmarks");
  });

  it("states the race's field under the race", async () => {
    renderApp("/setup/review", { wizard: full });
    const race = await screen.findByText("70.3 triathlon");
    const field = screen.getByText(
      "Compared against a synthetic field of finishers, not real race results.",
    );
    expect(race.tagName).toBe("DD");
    expect(field.tagName).toBe("DD");
    expect(race.nextElementSibling).toBe(field);
  });

  it("states no field for a race whose type has none", async () => {
    mockServer.use(
      http.get("*/api/events", () =>
        HttpResponse.json(
          MOCK_EVENTS.map((e) => ({
            ...e,
            field_source: "",
            field_synthetic: false,
            field_races: 0,
            field_years: "",
          })),
        ),
      ),
    );
    renderApp("/setup/review", { wizard: full });
    expect(await screen.findByText("70.3 triathlon")).toBeInTheDocument();
    expect(screen.queryByText(/^Compared against/)).not.toBeInTheDocument();
  });

  it("review shows the 422 detail (goal :03 trigger) and keeps the data", async () => {
    const { user } = renderApp("/setup/review", {
      wizard: { ...full, goal: { ...full.goal, goalSeconds: 25203 } },
    });
    await user.click(
      await screen.findByRole("button", { name: "Generate plan" }),
    );
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("goal_time_seconds");
    expect(screen.getByText("7:00:03")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Generate plan" })).toBeEnabled();
    expect(alert.parentElement).toHaveFocus();
  });

  it("review shows the can't-reach message when the API is down", async () => {
    mockServer.use(http.post("*/api/plans", () => HttpResponse.error()));
    const { user } = renderApp("/setup/review", { wizard: full });
    await user.click(
      await screen.findByRole("button", { name: "Generate plan" }),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /Can't reach the StrideOpt API/,
    );
  });
});
