import { describe, expect, it } from "vitest";
import type { PlanResult } from "../api/types";
import { addDays, mondayOf } from "../lib/dates";
import { RUNNING_PLANS, SAMPLE_PLAN, SAMPLE_PLAN_NOT_QUALIFIED } from "./data";

const START = "2027-01-04";

function minutesByWeek(plan: PlanResult): Map<string, number> {
  const weeks = new Map<string, number>();
  for (const d of plan.days) {
    const monday = mondayOf(d.date);
    weeks.set(monday, (weeks.get(monday) ?? 0) + d.duration_min);
  }
  return weeks;
}

function sessionsByWeek(plan: PlanResult): Map<string, { days: number; sessions: number }> {
  const weeks = new Map<string, { days: number; sessions: number }>();
  for (const d of plan.days) {
    const monday = mondayOf(d.date);
    const w = weeks.get(monday) ?? { days: 0, sessions: 0 };
    w.days += 1;
    if (d.sport !== "rest") w.sessions += 1;
    weeks.set(monday, w);
  }
  return weeks;
}

const RUNNING_FIXTURES = Object.entries(RUNNING_PLANS).flatMap(([type, plans]) => [
  [`sample_plan_run_${type}.json`, plans.qualified] as const,
  [`sample_plan_run_${type}_not_qualified.json`, plans.notQualified] as const,
]);

const TRIATHLON_FIXTURES = [
  ["sample_plan.json", SAMPLE_PLAN],
  ["sample_plan_not_qualified.json", SAMPLE_PLAN_NOT_QUALIFIED],
] as const;

function longestRunMinutes(plan: PlanResult): number {
  return Math.max(...plan.days.filter((d) => d.sport === "run").map((d) => d.duration_min));
}

function peakWeekMinutes(plan: PlanResult): number {
  return Math.max(...minutesByWeek(plan).values());
}

describe.each([...TRIATHLON_FIXTURES, ...RUNNING_FIXTURES])("%s", (_name, plan) => {
  it("has 111 consecutive days from 2027-01-04", () => {
    expect(plan.days).toHaveLength(111);
    plan.days.forEach((d, i) => {
      expect(d.date).toBe(addDays(START, i));
    });
    expect(addDays(START, 111)).toBe("2027-04-25");
  });

  it("comes from the mock search", () => {
    expect(plan.search_meta.mode).toBe("mock");
  });

  it("has 4-6 sessions in most full weeks", () => {
    const full = [...sessionsByWeek(plan).values()].filter((w) => w.days === 7);
    expect(full).toHaveLength(15);
    const typical = full.filter((w) => w.sessions >= 4 && w.sessions <= 6);
    expect(typical.length).toBeGreaterThanOrEqual(12);
  });

  it("builds to a peak and tapers in the last two weeks", () => {
    const minutes = [...minutesByWeek(plan).values()];
    const peak = Math.max(...minutes);
    const peakIndex = minutes.indexOf(peak);
    expect(peakIndex).toBeGreaterThan(2);
    expect(peakIndex).toBeLessThan(minutes.length - 3);
    for (const m of minutes.slice(-2)) expect(m).toBeLessThan(peak);
  });

  it("weekly_summary matches the day sums", () => {
    const expected = [...minutesByWeek(plan).entries()].map(([week_start, minutes_used]) => ({
      week_start,
      minutes_used,
      ceiling_minutes: 600,
    }));
    expect(plan.weekly_summary).toEqual(expected);
  });

  it("splits sum to the predicted finish", () => {
    const total = Object.values(plan.predicted_splits).reduce((a, b) => a + b, 0);
    expect(total).toBe(plan.predicted_finish_seconds);
  });

  it("has rest days shaped like the real API's", () => {
    for (const d of plan.days.filter((x) => x.sport === "rest")) {
      expect(d).toMatchObject({ workout_id: null, name: "Rest", duration_min: 0 });
      expect(d.segments_absolute).toEqual([]);
    }
  });

  it("has 3-5 provenance rows from the mock", () => {
    expect(plan.model_provenance.length).toBeGreaterThanOrEqual(3);
    expect(plan.model_provenance.length).toBeLessThanOrEqual(5);
    for (const p of plan.model_provenance) expect(p.source).toContain("mock");
  });
});

describe.each(TRIATHLON_FIXTURES)("%s (70.3)", (_name, plan) => {
  it("includes every sport and a brick", () => {
    const sports = new Set(plan.days.map((d) => d.sport));
    for (const s of ["swim", "bike", "run", "brick", "rest"] as const) {
      expect(sports).toContain(s);
    }
  });
});

describe.each(RUNNING_FIXTURES)("%s (running only)", (_name, plan) => {
  it("has only runs and rest days", () => {
    expect(new Set(plan.days.map((d) => d.sport))).toEqual(new Set(["run", "rest"]));
  });

  it("predicts one split, the run, as the API does for a single-sport race", () => {
    expect(plan.predicted_splits).toEqual({ run: plan.predicted_finish_seconds });
  });
});

describe("the running plans", () => {
  it.each([
    ["10k", 3000, 60, 90],
    ["half_marathon", 6600, 100, 130],
    ["marathon", 14_400, 150, 210],
  ] as const)(
    "%s: a goal of %i s and a longest run of %i-%i min",
    (type, goal, longestFrom, longestTo) => {
      const plans = RUNNING_PLANS[type];
      expect(plans).toBeDefined();
      if (!plans) return;
      expect(plans.qualified.goal_seconds).toBe(goal);
      expect(plans.qualified.predicted_finish_seconds).toBe(goal - 120);
      expect(plans.notQualified.goal_seconds).toBe(goal);
      expect(plans.notQualified.miss_seconds).toBe(180);
      const longest = longestRunMinutes(plans.qualified);
      expect(longest).toBeGreaterThanOrEqual(longestFrom);
      expect(longest).toBeLessThanOrEqual(longestTo);
    },
  );

  it("train more each week the longer the race", () => {
    const peaks = ["10k", "half_marathon", "marathon"].map((type) => {
      const plans = RUNNING_PLANS[type];
      return plans ? peakWeekMinutes(plans.qualified) : NaN;
    });
    expect(peaks).toEqual([...peaks].sort((a, b) => a - b));
    expect(new Set(peaks).size).toBe(3);
  });
});

describe("the qualified fixture", () => {
  it("is qualified, 2 minutes under a 7:00 goal", () => {
    expect(SAMPLE_PLAN.qualified).toBe(true);
    expect(SAMPLE_PLAN.goal_seconds).toBe(25200);
    expect(SAMPLE_PLAN.predicted_finish_seconds).toBe(25080);
    expect(SAMPLE_PLAN.miss_seconds).toBeNull();
  });
});

describe("the not-qualified fixture", () => {
  it("misses the goal by 180 s", () => {
    const p = SAMPLE_PLAN_NOT_QUALIFIED;
    expect(p.qualified).toBe(false);
    expect(p.goal_seconds).toBe(25200);
    expect(p.predicted_finish_seconds).toBe(25380);
    expect(p.miss_seconds).toBe(180);
    expect(p.predicted_finish_seconds - p.goal_seconds).toBe(180);
  });
});
