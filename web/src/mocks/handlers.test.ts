import { beforeEach, describe, expect, it } from "vitest";
import { apiBaseUrl } from "../api/client";
import type { JobStatus, PlanResult, Profile } from "../api/types";
import type { EventSummary } from "../api/types";
import { DEMO_PLANS, demoPlanFor, MOCK_EVENTS, MOCK_STRATA } from "./data";
import { createHandlers, listEvents } from "./handlers";
import { mockServer } from "./server";
import { mockOutcome, mockTimeline } from "./timeline";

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

function demoPlan(type: string): PlanResult {
  const plan = DEMO_PLANS[type];
  if (!plan) throw new Error(`no precomputed plan for '${type}'`);
  return plan;
}

const TRIATHLON_PLAN = demoPlan("ironman_70_3");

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
  it("is keyed on the goal's seconds: :02 fails, :03 is invalid, any other gets the plan", () => {
    expect(mockOutcome(25202)).toBe("failed");
    expect(mockOutcome(25203)).toBe("invalid");
    expect(mockOutcome(25200)).toBe("plan");
    expect(mockOutcome(25201)).toBe("plan");
    expect(mockOutcome(25259)).toBe("plan");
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

  it("a plan job's id is derived from the race's distance, so a link to it is stable", async () => {
    expect(await createJob(25200)).toBe("demo-ironman_70_3");
    for (const [eventId, jobId] of [
      ["10k", "demo-10k"],
      ["half_marathon", "demo-half_marathon"],
      ["marathon", "demo-marathon"],
      ["synthetic-marathon", "demo-marathon"],
      ["synthetic-703", "demo-ironman_70_3"],
    ]) {
      const res = await post({ ...profile(25200), goal_event_id: eventId });
      expect(await res.json()).toEqual({ job_id: jobId });
    }
  });

  it("a failing (:02) job gets a fresh random id each time", async () => {
    const a = await createJob(25202);
    const b = await createJob(25202);
    expect(a).not.toBe(b);
    expect(a).not.toMatch(/^demo-/);
  });

  it("a second job for the same distance starts its timeline again", async () => {
    const id = await createJob(25200);
    clock += 6000;
    expect((await getJob(id)).status).toBe("done");
    expect(await createJob(25200)).toBe(id);
    expect(await getJob(id)).toMatchObject({ status: "queued", result: null });
  });

  describe("in a fresh page, with no job created", () => {
    it.each([
      ["demo-10k", "10k"],
      ["demo-half_marathon", "half_marathon"],
      ["demo-marathon", "marathon"],
      ["demo-ironman_70_3", "ironman_70_3"],
    ])("GET /api/plans/%s is the finished precomputed plan of the generic race", async (id, type) => {
      expect(await getJob(id)).toEqual({
        job_id: id,
        goal_event_id: type,
        status: "done",
        progress: 1,
        error: null,
        result: demoPlan(type),
      });
    });

    it("its exports are served", async () => {
      const csv = await fetch(`${BASE}/api/plans/demo-marathon/export.csv`);
      expect(csv.status).toBe(200);
      expect(csv.headers.get("Content-Disposition")).toBe(
        'attachment; filename="strideopt-plan-demo-marathon.csv"',
      );
      const rows = (await csv.text()).trimEnd().split("\n");
      expect(rows).toHaveLength(demoPlan("marathon").days.length + 1);
      const ics = await fetch(`${BASE}/api/plans/demo-marathon/export.ics`);
      expect(ics.status).toBe(200);
      expect(await ics.text()).toContain("UID:demo-marathon-");
    });

    it("a demo id for no distance is not found", async () => {
      for (const path of ["demo-5k", "demo-", "demo-5k/export.csv"]) {
        const res = await fetch(`${BASE}/api/plans/${path}`);
        expect(res.status).toBe(404);
        expect(await res.json()).toEqual({ detail: "plan not found" });
      }
    });
  });

  it("a job follows the timeline and ends done with the precomputed plan, unaltered", async () => {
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
    expect(done.result).toEqual(TRIATHLON_PLAN);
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

  it("serves the precomputed plan whatever the goal: never re-anchored to it", async () => {
    for (const goal of [3000, 25_200, 30_001, 99_999]) {
      const result = await doneResult("ironman_70_3", goal);
      expect(result).toEqual(TRIATHLON_PLAN);
      expect(result?.goal_seconds).toBe(TRIATHLON_PLAN.goal_seconds);
      expect(result?.predicted_finish_seconds).toBe(TRIATHLON_PLAN.predicted_finish_seconds);
    }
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
    "%s gets the precomputed plan for its distance, unaltered",
    async (id, event) => {
      const plan = demoPlan(event.event_type);
      expect(demoPlanFor(event)).toBe(plan);
      const splitSports = Object.keys(plan.predicted_splits).filter((k) => !/^t\d$/.test(k));
      expect(splitSports).toEqual(event.sports);
      const result = await doneResult(id, 6000);
      const daySports = sportsOf(result);
      for (const sport of event.sports) expect(daySports).toContain(sport);
      if (event.sports.join() === "run") expect(daySports).toEqual(new Set(["run", "rest"]));
      expect(result).toEqual(plan);
      expect(result?.predicted_finish_seconds).toBe(plan.predicted_finish_seconds);
      expect(result?.predicted_splits).toEqual(plan.predicted_splits);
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
    expect(rows).toHaveLength(TRIATHLON_PLAN.days.length + 1);
    const first = TRIATHLON_PLAN.days[0];
    expect(rows[1]).toBe(
      `${first?.date ?? ""},${first?.sport ?? ""},${first?.name ?? ""},${String(first?.duration_min)}`,
    );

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
    const workouts = TRIATHLON_PLAN.days.filter((d) => d.sport !== "rest");
    expect(text.match(/BEGIN:VEVENT\r\n/g)).toHaveLength(workouts.length);
    const firstWorkout = workouts[0]?.date.replace(/-/g, "") ?? "";
    expect(text).toContain(`DTSTART;VALUE=DATE:${firstWorkout}\r\n`);
  });

  describe("sync mode: POST /api/plans/run and the posted exports", () => {
    async function run(body: unknown): Promise<Response> {
      return fetch(`${BASE}/api/plans/run`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
    }

    async function postExport(kind: "csv" | "ics", body: unknown): Promise<Response> {
      return fetch(`${BASE}/api/exports/plan.${kind}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
    }

    it.each(MOCK_EVENTS.map((e) => [e.id, e] as const))(
      "%s gets the precomputed plan for its distance at once, unaltered",
      async (id, event) => {
        const res = await run({ ...profile(6000), goal_event_id: id });
        expect(res.status).toBe(200);
        expect(await res.json()).toEqual({
          goal_event_id: id,
          result: demoPlan(event.event_type),
        });
      },
    );

    it("a :02 goal is 422 'no feasible schedule: …'", async () => {
      const res = await run(profile(25202));
      expect(res.status).toBe(422);
      expect(await res.json()).toEqual({ detail: "no feasible schedule: mock" });
    });

    it("a :03 goal and an unknown event are validation 422s, as for a job", async () => {
      const bad = await run(profile(25203));
      expect(bad.status).toBe(422);
      expect(await bad.json()).toEqual({ detail: "goal_time_seconds: mock validation error" });
      const unknown = await run({ ...profile(25200), goal_event_id: "nope" });
      expect(unknown.status).toBe(422);
      expect(await unknown.json()).toEqual({ detail: "goal_event_id: unknown event" });
    });

    it("answers after runDelayMs when one is given", async () => {
      mockServer.use(...createHandlers({ baseUrl: BASE, runDelayMs: 200 }));
      const start = performance.now();
      expect((await run(profile(25200))).status).toBe(200);
      expect(performance.now() - start).toBeGreaterThanOrEqual(150);
    });

    it("a posted plan's exports are the job exports' files, named strideopt-plan.<ext>", async () => {
      const id = await createJob(25200);
      clock += 6000;
      for (const kind of ["csv", "ics"] as const) {
        const posted = await postExport(kind, TRIATHLON_PLAN);
        expect(posted.status).toBe(200);
        expect(posted.headers.get("Content-Disposition")).toBe(
          `attachment; filename="strideopt-plan.${kind}"`,
        );
        const job = await fetch(`${BASE}/api/plans/${id}/export.${kind}`);
        expect(posted.headers.get("Content-Type")).toBe(job.headers.get("Content-Type"));
        const strip = (text: string) => text.replace(/^UID:.*$/gm, "UID");
        expect(strip(await posted.text())).toBe(strip(await job.text()));
      }
    });

    it("an export of something that is not a plan is a 422", async () => {
      const res = await postExport("csv", { nope: true });
      expect(res.status).toBe(422);
      expect(await res.json()).toEqual({ detail: "body: mock could not read the plan" });
    });
  });
});
