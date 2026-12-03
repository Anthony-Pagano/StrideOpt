import { beforeEach, describe, expect, it } from "vitest";
import { apiBaseUrl } from "../api/client";
import type { JobStatus, PlanResult, Profile } from "../api/types";
import type { EventSummary } from "../api/types";
import {
  MOCK_EVENTS,
  MOCK_STRATA,
  RUNNING_PLANS,
  SAMPLE_PLAN,
  SAMPLE_PLAN_NOT_QUALIFIED,
  samplePlansFor,
  TRIATHLON_PLANS,
  type SamplePlans,
} from "./data";
import { createHandlers, listEvents } from "./handlers";
import { mockServer } from "./server";
import { anchorResult, mockOutcome, mockTimeline } from "./timeline";

const BASE = apiBaseUrl();

function profile(goalSeconds: number): Profile {
  return {
    goal_event_id: "ironman_70_3",
    goal_time_seconds: goalSeconds,
    block_start_date: "2027-01-04",
    race_date: "2027-04-25",
    weekly_hours_ceiling: 10,
    gender: "male",
    age_group: "40-44",
    benchmarks: {
      bike: { ftp_watts: 250, twenty_min_power_watts: null },
      run: { five_k_seconds: 1260, ten_k_seconds: null },
      swim: null,
    },
    recent_weekly_hours: { swim: 0, bike: 4, run: 3 },
  };
}

function running(type: string): SamplePlans {
  const plans = RUNNING_PLANS[type];
  if (!plans) throw new Error(`no running sample plans for '${type}'`);
  return plans;
}

function splitTotal(r: PlanResult): number {
  return Object.values(r.predicted_splits).reduce((a, b) => a + b, 0);
}

describe("mockTimeline", () => {
  it("queues, runs, drops once, and finishes at 6 s", () => {
    expect(mockTimeline(0)).toEqual({ status: "queued", progress: 0 });
    expect(mockTimeline(499)).toEqual({ status: "queued", progress: 0 });
    expect(mockTimeline(500)).toEqual({ status: "running", progress: 0 });
    expect(mockTimeline(1500).progress).toBeCloseTo(0.3);
    // the simulated retry drop
    expect(mockTimeline(2400).progress).toBeGreaterThan(mockTimeline(2700).progress);
    expect(mockTimeline(2700)).toEqual({ status: "running", progress: 0.1 });
    expect(mockTimeline(4500).progress).toBeCloseTo(0.55);
    expect(mockTimeline(5999).status).toBe("running");
    expect(mockTimeline(6000)).toEqual({ status: "done", progress: 1 });
    expect(mockTimeline(60_000)).toEqual({ status: "done", progress: 1 });
  });
});

describe("mockOutcome", () => {
  it("is keyed on the goal's seconds", () => {
    expect(mockOutcome(25201)).toBe("not_qualified");
    expect(mockOutcome(25202)).toBe("failed");
    expect(mockOutcome(25203)).toBe("invalid");
    expect(mockOutcome(25200)).toBe("qualified");
    expect(mockOutcome(25259)).toBe("qualified");
  });
});

describe("anchorResult", () => {
  it("anchorResult keeps splits summing to the predicted time", () => {
    for (const goal of [25200, 10_807, 16_199, 30_001]) {
      const q = anchorResult(SAMPLE_PLAN, goal, "qualified");
      expect(q.qualified).toBe(true);
      expect(q.goal_seconds).toBe(goal);
      expect(q.predicted_finish_seconds).toBe(goal - 120);
      expect(q.miss_seconds).toBeNull();
      expect(splitTotal(q)).toBe(goal - 120);

      const n = anchorResult(SAMPLE_PLAN_NOT_QUALIFIED, goal, "not_qualified");
      expect(n.qualified).toBe(false);
      expect(n.goal_seconds).toBe(goal);
      expect(n.predicted_finish_seconds).toBe(goal + 180);
      expect(n.miss_seconds).toBe(180);
      expect(splitTotal(n)).toBe(goal + 180);
    }
  });

  it("keeps the days and does not modify the fixture", () => {
    const before = structuredClone(SAMPLE_PLAN);
    const r = anchorResult(SAMPLE_PLAN, 18_000, "qualified");
    expect(r.days).toEqual(SAMPLE_PLAN.days);
    expect(r.weekly_summary).toEqual(SAMPLE_PLAN.weekly_summary);
    expect(SAMPLE_PLAN).toEqual(before);
  });
});

describe("handlers", () => {
  let clock = 0;

  beforeEach(() => {
    clock = 5_000_000;
    mockServer.use(...createHandlers({ baseUrl: BASE, now: () => clock }));
  });

  async function post(body: unknown): Promise<Response> {
    return fetch(`${BASE}/api/plans`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  }

  async function createJob(goal: number): Promise<string> {
    const res = await post(profile(goal));
    expect(res.status).toBe(202);
    return ((await res.json()) as { job_id: string }).job_id;
  }

  async function getJob(id: string): Promise<JobStatus> {
    const res = await fetch(`${BASE}/api/plans/${id}`);
    expect(res.status).toBe(200);
    return (await res.json()) as JobStatus;
  }

  it("serves health, events and strata", async () => {
    expect(await (await fetch(`${BASE}/api/health`)).json()).toEqual({ status: "ok" });
    expect(await (await fetch(`${BASE}/api/events`)).json()).toEqual(
      MOCK_EVENTS.filter((e) => e.generic),
    );
    const strata = await fetch(`${BASE}/api/events/marathon/strata`);
    expect(await strata.json()).toEqual(MOCK_STRATA);
  });

  it("has the fixture's events: four generic races, then four specific ones, all with a synthetic field", () => {
    const field = {
      field_source: "synthetic fixture — not real data",
      field_synthetic: true,
      field_races: 1,
      field_years: "2025",
    };
    const generic = (id: string, name: string, sports: string[]) => ({
      id,
      name,
      event_type: id,
      location: "",
      sports,
      generic: true,
      ...field,
    });
    const specific = (id: string, name: string, type: string, sports: string[]) => ({
      id,
      name,
      event_type: type,
      location: "Nowhere",
      sports,
      generic: false,
      ...field,
    });
    expect(MOCK_EVENTS).toEqual([
      generic("10k", "10 km", ["run"]),
      generic("half_marathon", "Half marathon", ["run"]),
      generic("marathon", "Marathon", ["run"]),
      generic("ironman_70_3", "70.3 triathlon", ["swim", "bike", "run"]),
      specific("synthetic-10k", "Synthetic 10K (not a real race)", "10k", ["run"]),
      specific("synthetic-703", "Synthetic 70.3 (not a real race)", "ironman_70_3", [
        "swim",
        "bike",
        "run",
      ]),
      specific(
        "synthetic-half-marathon",
        "Synthetic Half Marathon (not a real race)",
        "half_marathon",
        ["run"],
      ),
      specific("synthetic-marathon", "Synthetic Marathon (not a real race)", "marathon", [
        "run",
      ]),
    ]);
  });

  it("lists generic races by default and every event, generic first, with ?all=true", async () => {
    const ids = async (query: string) =>
      ((await (await fetch(`${BASE}/api/events${query}`)).json()) as EventSummary[]).map(
        (e) => e.id,
      );
    const generic = ["10k", "half_marathon", "marathon", "ironman_70_3"];
    expect(await ids("")).toEqual(generic);
    expect(await ids("?all=false")).toEqual(generic);
    expect(await ids("?all=true")).toEqual([
      ...generic,
      "synthetic-10k",
      "synthetic-703",
      "synthetic-half-marathon",
      "synthetic-marathon",
    ]);
    const bad = await fetch(`${BASE}/api/events?all=yes`);
    expect(bad.status).toBe(422);
    expect(await bad.json()).toEqual({ detail: "all: must be true or false" });
  });

  it("lists every event by default when none is generic, as the API does", () => {
    const specific = MOCK_EVENTS.filter((e) => !e.generic);
    expect(listEvents(specific, false)).toEqual(specific);
    expect(listEvents([...specific].reverse(), true)).toEqual([...specific].reverse());
    expect(listEvents([...specific, ...MOCK_EVENTS.filter((e) => e.generic)], true)).toEqual(
      MOCK_EVENTS,
    );
  });

  it("accepts a specific race for strata and plans", async () => {
    expect((await fetch(`${BASE}/api/events/synthetic-703/strata`)).status).toBe(200);
    const res = await post({ ...profile(25200), goal_event_id: "synthetic-703" });
    expect(res.status).toBe(202);
  });

  it("strata for an unknown event → 404", async () => {
    const res = await fetch(`${BASE}/api/events/nope/strata`);
    expect(res.status).toBe(404);
    expect(await res.json()).toEqual({ detail: "unknown event 'nope'" });
  });

  it("POST with goal :03 returns 422 detail 'goal_time_seconds: mock validation error'", async () => {
    const res = await post(profile(25203));
    expect(res.status).toBe(422);
    expect(await res.json()).toEqual({ detail: "goal_time_seconds: mock validation error" });
  });

  it("POST with an unknown event returns 422", async () => {
    const res = await post({ ...profile(25200), goal_event_id: "nope" });
    expect(res.status).toBe(422);
    expect(await res.json()).toEqual({ detail: "goal_event_id: unknown event" });
  });

  it("POST returns distinct job ids", async () => {
    const a = await createJob(25200);
    const b = await createJob(25200);
    expect(a).not.toBe(b);
  });

  it("a job follows the timeline and ends done with an anchored result", async () => {
    const id = await createJob(27_001);
    const start = clock;
    expect(await getJob(id)).toEqual({
      job_id: id,
      goal_event_id: "ironman_70_3",
      status: "queued",
      progress: 0,
      error: null,
      result: null,
    });
    clock = start + 2700;
    expect(await getJob(id)).toMatchObject({ status: "running", progress: 0.1, result: null });
    clock = start + 6000;
    const done = await getJob(id);
    expect(done.status).toBe("done");
    expect(done.goal_event_id).toBe("ironman_70_3");
    expect(done.error).toBeNull();
    expect(done.result).toEqual(anchorResult(SAMPLE_PLAN_NOT_QUALIFIED, 27_001, "not_qualified"));
  });

  it("a :02 job ends failed with error 'mock: no feasible schedule' and result null", async () => {
    const id = await createJob(25202);
    const start = clock;
    clock = start + 2400;
    expect(await getJob(id)).toMatchObject({ status: "running", error: null });
    clock = start + 2500;
    expect(await getJob(id)).toEqual({
      job_id: id,
      goal_event_id: "ironman_70_3",
      status: "failed",
      progress: 0.6,
      error: "mock: no feasible schedule",
      result: null,
    });
    clock = start + 60_000;
    expect((await getJob(id)).status).toBe("failed");
    const res = await fetch(`${BASE}/api/plans/${id}/export.csv`);
    expect(res.status).toBe(409);
  });

  async function doneResult(eventId: string, goal: number): Promise<PlanResult | null> {
    const res = await post({ ...profile(goal), goal_event_id: eventId });
    expect(res.status).toBe(202);
    const id = ((await res.json()) as { job_id: string }).job_id;
    clock += 6000;
    const done = await getJob(id);
    expect(done).toMatchObject({ status: "done", goal_event_id: eventId });
    return done.result;
  }

  function sportsOf(result: PlanResult | null): Set<string> {
    return new Set(result?.days.map((d) => d.sport));
  }

  it("serves a running-only plan for a marathon goal", async () => {
    const result = await doneResult("marathon", 12_600);
    expect(sportsOf(result)).toEqual(new Set(["run", "rest"]));
    expect(result?.predicted_splits).toEqual({ run: 12_480 });
    expect(result).toEqual(anchorResult(running("marathon").qualified, 12_600, "qualified"));
  });

  it("serves the 10 km running plan for a 10 km goal", async () => {
    const result = await doneResult("10k", 2700);
    expect(sportsOf(result)).toEqual(new Set(["run", "rest"]));
    expect(result).toEqual(anchorResult(running("10k").qualified, 2700, "qualified"));
  });

  it("serves the triathlon plan for a 70.3 goal", async () => {
    const result = await doneResult("ironman_70_3", 25_200);
    expect(sportsOf(result)).toEqual(new Set(["swim", "bike", "run", "brick", "rest"]));
    expect(result).toEqual(anchorResult(SAMPLE_PLAN, 25_200, "qualified"));
  });

  it("a :01 goal for a running race gives the running plan, not qualified", async () => {
    const result = await doneResult("half_marathon", 6301);
    expect(result).toMatchObject({
      qualified: false,
      goal_seconds: 6301,
      predicted_finish_seconds: 6481,
      miss_seconds: 180,
      predicted_splits: { run: 6481 },
    });
    expect(result).toEqual(
      anchorResult(running("half_marathon").notQualified, 6301, "not_qualified"),
    );
  });

  it("a :02 goal for a running race fails", async () => {
    const res = await post({ ...profile(10_802), goal_event_id: "marathon" });
    expect(res.status).toBe(202);
    const id = ((await res.json()) as { job_id: string }).job_id;
    clock += 6000;
    expect(await getJob(id)).toMatchObject({
      status: "failed",
      error: "mock: no feasible schedule",
    });
  });

  it.each(MOCK_EVENTS.map((e) => [e.id, e] as const))(
    "%s gets a sample plan of its own sports and distance",
    async (id, event) => {
      const plans = samplePlansFor(event);
      const runningOnly = event.sports.join() === "run";
      expect(plans).toBe(runningOnly ? running(event.event_type) : TRIATHLON_PLANS);
      for (const plan of [plans.qualified, plans.notQualified]) {
        const splitSports = Object.keys(plan.predicted_splits).filter((k) => !/^t\d$/.test(k));
        expect(splitSports).toEqual(event.sports);
      }
      const result = await doneResult(id, 6000);
      expect(result?.days).toEqual(plans.qualified.days);
    },
  );

  it("unknown job → 404 {detail}", async () => {
    const res = await fetch(`${BASE}/api/plans/does-not-exist`);
    expect(res.status).toBe(404);
    expect(await res.json()).toEqual({ detail: "plan not found" });
    const exp = await fetch(`${BASE}/api/plans/does-not-exist/export.ics`);
    expect(exp.status).toBe(404);
    expect(await exp.json()).toEqual({ detail: "plan not found" });
  });

  it("export before done → 409; after done → 200 text/csv and text/calendar", async () => {
    const id = await createJob(25200);
    for (const kind of ["csv", "ics"]) {
      const early = await fetch(`${BASE}/api/plans/${id}/export.${kind}`);
      expect(early.status).toBe(409);
      expect(await early.json()).toEqual({ detail: "plan is not finished" });
    }

    clock += 6000;
    const csv = await fetch(`${BASE}/api/plans/${id}/export.csv`);
    expect(csv.status).toBe(200);
    expect(csv.headers.get("Content-Type")).toBe("text/csv; charset=utf-8");
    expect(csv.headers.get("Content-Disposition")).toBe(
      `attachment; filename="strideopt-plan-${id}.csv"`,
    );
    const rows = (await csv.text()).trimEnd().split("\n");
    expect(rows[0]).toBe("date,sport,workout,duration_min");
    expect(rows).toHaveLength(SAMPLE_PLAN.days.length + 1);
    const first = SAMPLE_PLAN.days[0];
    expect(rows[1]).toBe(`${first?.date ?? ""},${first?.sport ?? ""},${first?.name ?? ""},0`);

    const ics = await fetch(`${BASE}/api/plans/${id}/export.ics`);
    expect(ics.status).toBe(200);
    expect(ics.headers.get("Content-Type")).toBe("text/calendar; charset=utf-8");
    expect(ics.headers.get("Content-Disposition")).toBe(
      `attachment; filename="strideopt-plan-${id}.ics"`,
    );
    const text = await ics.text();
    expect(text.startsWith("BEGIN:VCALENDAR\r\n")).toBe(true);
    expect(text.endsWith("END:VCALENDAR\r\n")).toBe(true);
    expect(text.replace(/\r\n/g, "")).not.toMatch(/[\r\n]/);
    const workouts = SAMPLE_PLAN.days.filter((d) => d.sport !== "rest").length;
    expect(text.match(/BEGIN:VEVENT\r\n/g)).toHaveLength(workouts);
    expect(text).toContain("DTSTART;VALUE=DATE:20270105\r\n");
  });
});
