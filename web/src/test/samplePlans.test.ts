import { describe, expect, it } from "vitest";
import type { PlanResult } from "../api/types";
import { addDays, mondayOf } from "../lib/dates";
import { SAMPLE_PLAN, SAMPLE_PLAN_NOT_QUALIFIED } from "./samplePlans";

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

const TRIATHLON_FIXTURES = [
  ["sample_plan.json", SAMPLE_PLAN],
  ["sample_plan_not_qualified.json", SAMPLE_PLAN_NOT_QUALIFIED],
] as const;

describe.each(TRIATHLON_FIXTURES)("%s", (_name, plan) => {
  it("has 111 consecutive days from 2027-01-04", () => {
    expect(plan.days).toHaveLength(111);
    plan.days.forEach((d, i) => {
      expect(d.date).toBe(addDays(START, i));
    });
    expect(addDays(START, 111)).toBe("2027-04-25");
  });

  it("is marked as hand-made, not engine output", () => {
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
