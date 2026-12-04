import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Day, PlanResult } from "../api/types";
import { addDays } from "../lib/dates";
import { SAMPLE_PLAN } from "../test/samplePlans";
import { PlanView } from "./PlanView";

function restDay(date: string): Day {
  return {
    date,
    sport: "rest",
    workout_id: null,
    name: "Rest",
    duration_min: 0,
    segments_absolute: [],
  };
}

function nearlyAllRest(): PlanResult {
  const days = Array.from({ length: 111 }, (_, i) =>
    restDay(addDays("2027-01-04", i)),
  );
  days[2] = {
    date: "2027-01-06",
    sport: "run",
    workout_id: "w1",
    name: "Easy run",
    duration_min: 45,
    segments_absolute: [],
  };
  return { ...SAMPLE_PLAN, days };
}

// Column headers of the calendar grid only; the assumptions table has its own.
function calendarHeaders(): HTMLElement[] {
  return screen
    .queryAllByRole("columnheader")
    .filter((h) => h.closest("details") === null);
}

function setWide(matches: boolean) {
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches,
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(() => false),
  }));
}

function renderView(
  result: PlanResult,
  raceName: string | null = null,
  eventType: string | null = null,
) {
  return render(
    <MemoryRouter initialEntries={["/plans/job1"]}>
      <Routes>
        <Route
          path="/plans/:jobId"
          element={
            <PlanView
              planId="job1"
              result={result}
              raceName={raceName}
              eventType={eventType}
              download={() => Promise.resolve()}
            />
          }
        >
          <Route path="days/:date" element={<p>child</p>} />
        </Route>
      </Routes>
    </MemoryRouter>,
  );
}

afterEach(() => {
  setWide(false);
  vi.unstubAllEnvs();
});

describe("PlanView", () => {
  const DEMO_NOTE = /^Demo: the optimiser's plan for a sample athlete at this distance/;

  it("in mock mode says the plan is a sample athlete's and names their goal and benchmarks", () => {
    vi.stubEnv("VITE_USE_MOCK", "true");
    const { unmount } = renderView(SAMPLE_PLAN, "70.3 triathlon", "ironman_70_3");
    const header = screen.getByRole("heading", { level: 2 }).closest("header");
    if (!header) throw new Error("no plan header");
    expect(within(header).getByText(DEMO_NOTE)).toHaveTextContent(
      "Of your answers, only the race's distance is used.",
    );
    expect(
      within(header).getByText(
        "Sample athlete: goal 5:30:00; bike FTP 250 W, 10 km run in 45:00, " +
          "400 m swim in 7:20, 200 m swim in 3:30.",
      ),
    ).toBeVisible();
    unmount();

    renderView(SAMPLE_PLAN, "10 km", "10k");
    expect(screen.getByText("Sample athlete: goal 49:00; 10 km run in 50:00.")).toBeVisible();
  });

  it("in mock mode says it is a demo before the race's event type is known", () => {
    vi.stubEnv("VITE_USE_MOCK", "true");
    renderView(SAMPLE_PLAN);
    expect(screen.getByText(DEMO_NOTE)).toBeVisible();
    expect(screen.queryByText(/^Sample athlete:/)).not.toBeInTheDocument();
  });

  it("says nothing about a demo against the real API", () => {
    vi.stubEnv("VITE_USE_MOCK", "false");
    renderView(SAMPLE_PLAN, "70.3 triathlon", "ironman_70_3");
    expect(screen.queryByText(/^Demo:/)).not.toBeInTheDocument();
    expect(screen.queryByText(/^Sample athlete:/)).not.toBeInTheDocument();
  });

  it("states the race and the plan's recorded field under the headline, visible on first render", () => {
    renderView(
      {
        ...SAMPLE_PLAN,
        field: {
          source: "Example archive",
          synthetic: false,
          pooled: true,
          races: 4,
          years: "2015,2016,2017,2019",
        },
      },
      "Marathon",
    );
    const header = screen.getByRole("heading", { level: 2 }).closest("header");
    if (!header) throw new Error("no plan header");
    const race = within(header).getByText("Race: Marathon");
    const field = within(header).getByText(
      "Compared against results from 4 races (2015–2017, 2019). Source: Example archive.",
    );
    for (const el of [race, field]) {
      expect(el).toBeVisible();
      expect(el.closest("details")).toBeNull();
    }
  });

  it("says the field was not recorded for a plan made before plans recorded it", () => {
    const old: PlanResult = { ...SAMPLE_PLAN };
    delete old.field; // the shape of a result stored before the field was recorded
    renderView(old);
    const header = screen.getByRole("heading", { level: 2 }).closest("header");
    if (!header) throw new Error("no plan header");
    expect(
      within(header).getByText("The field this plan was compared against was not recorded."),
    ).toBeVisible();
    expect(screen.queryByText(/^Compared against/)).not.toBeInTheDocument();
    expect(within(header).queryByText(/^Race:/)).not.toBeInTheDocument();
  });

  it("shows the header, the approximate note and the splits in race order", () => {
    const result: PlanResult = {
      ...SAMPLE_PLAN,
      qualified: true,
      goal_seconds: 25200,
      predicted_finish_seconds: 25080,
      predicted_splits: {
        run: 7200,
        zzz: 5,
        t2: 60,
        bike: 9000,
        swim: 1800,
        t1: 90,
      },
    };
    renderView(result);
    expect(
      screen.getByRole("heading", { level: 1, name: "Your plan" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", {
        level: 2,
        name: "On track: predicted 6:58 vs goal 7:00",
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Predictions are approximate, to within a few minutes."),
    ).toBeInTheDocument();
    const labels = screen.getAllByRole("term").map((t) => t.textContent);
    expect(labels).toEqual(["Swim", "T1", "Bike", "T2", "Run", "zzz"]);
    expect(screen.getByText("0:30:00")).toBeInTheDocument();
  });

  it("every week shows 'uses x of y h' even when nearly all rest", () => {
    renderView(nearlyAllRest());
    expect(screen.getAllByText(/^uses .* of 10 h$/)).toHaveLength(16);
    expect(screen.getAllByText(/^Week \d+ · /)).toHaveLength(16);
  });

  it("rest days are not links; workout days link to days/<date>", () => {
    renderView(nearlyAllRest());
    const links = screen.getAllByRole("link");
    expect(links).toHaveLength(1);
    expect(links[0]).toHaveAttribute("href", "/plans/job1/days/2027-01-06");
    expect(
      within(links[0] as HTMLElement).getByText("45 min"),
    ).toBeInTheDocument();
    expect(screen.getAllByText("Rest").length).toBeGreaterThan(100);
  });

  it("each sport shows its text label inside its workout link, not only a colour", () => {
    const sports = [
      ["swim", "Swim"],
      ["bike", "Bike"],
      ["run", "Run"],
      ["brick", "Brick"],
    ] as const;
    const base = nearlyAllRest();
    const days = base.days.map((d) => d);
    sports.forEach(([sport], i) => {
      days[i] = {
        date: addDays("2027-01-04", i),
        sport,
        workout_id: `w-${sport}`,
        name: `${sport} session`,
        duration_min: 30 + i,
        segments_absolute: [],
      };
    });
    renderView({ ...base, days });
    for (const [sport, label] of sports) {
      const link = screen.getAllByRole("link").find((a) =>
        a.getAttribute("href")?.endsWith(
          `/days/${addDays(
            "2027-01-04",
            sports.findIndex(([s]) => s === sport),
          )}`,
        ),
      );
      expect(link).toBeDefined();
      expect(within(link as HTMLElement).getByText(label)).toBeInTheDocument();
    }
  });

  it("default view is list on narrow screens and grid at >=768px; the toggle switches", async () => {
    const user = userEvent.setup();
    const { unmount } = renderView(nearlyAllRest());
    expect(screen.getByRole("button", { name: "List" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(calendarHeaders()).toHaveLength(0);
    await user.click(screen.getByRole("button", { name: "Calendar" }));
    expect(screen.getByRole("button", { name: "Calendar" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(calendarHeaders().length).toBeGreaterThan(0);
    unmount();

    setWide(true);
    renderView(nearlyAllRest());
    expect(screen.getByRole("button", { name: "Calendar" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await user.click(screen.getByRole("button", { name: "List" }));
    expect(calendarHeaders()).toHaveLength(0);
  });
});
