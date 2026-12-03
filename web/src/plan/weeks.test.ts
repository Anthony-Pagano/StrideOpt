import { describe, expect, it } from "vitest";
import type { Day, WeekSummary } from "../api/types";
import { addDays } from "../lib/dates";
import { SAMPLE_PLAN } from "../test/samplePlans";
import { buildWeeks } from "./weeks";

function rest(date: string): Day {
  return {
    date,
    sport: "rest",
    workout_id: null,
    name: "Rest",
    duration_min: 0,
    segments_absolute: [],
  };
}
function span(start: string, n: number): Day[] {
  return Array.from({ length: n }, (_, i) => rest(addDays(start, i)));
}

describe("buildWeeks", () => {
  it("a block starting on Wednesday has two empty leading cells", () => {
    const [w] = buildWeeks(span("2027-01-06", 10), []);
    expect(w?.monday).toBe("2027-01-04");
    expect(w?.cells.slice(0, 2).map((c) => c.kind)).toEqual(["empty", "empty"]);
    expect(w?.cells[2]?.kind).toBe("day");
  });

  it("the race date (last day + 1) is a race cell in the right column", () => {
    const weeks = buildWeeks(span("2027-01-04", 4), []);
    const w = weeks[0];
    expect(w?.cells).toHaveLength(7);
    expect(w?.cells[4]).toEqual({ kind: "race", date: "2027-01-08" });
    expect(w?.cells.slice(5).every((c) => c.kind === "empty")).toBe(true);
  });

  it("a race on a Monday adds a final week whose first cell is the race", () => {
    const weeks = buildWeeks(span("2027-01-04", 7), []);
    expect(weeks).toHaveLength(2);
    expect(weeks[1]?.cells[0]).toEqual({ kind: "race", date: "2027-01-11" });
    expect(weeks[1]?.index).toBe(2);
  });

  it("summaries are matched by the Monday of week_start", () => {
    const s: WeekSummary[] = [{ week_start: "2027-01-06", minutes_used: 60, ceiling_minutes: 600 }];
    const weeks = buildWeeks(span("2027-01-04", 14), s);
    expect(weeks[0]?.summary).toEqual(s[0]);
    expect(weeks[1]?.summary).toBeNull();
  });

  it("sample_plan: 16 weeks, 7 cells each", () => {
    const weeks = buildWeeks(SAMPLE_PLAN.days, SAMPLE_PLAN.weekly_summary);
    expect(weeks).toHaveLength(16);
    expect(weeks.every((w) => w.cells.length === 7)).toBe(true);
    expect(weeks.every((w) => w.summary !== null)).toBe(true);
    expect(weeks[15]?.cells[6]).toEqual({ kind: "race", date: "2027-04-25" });
  });
});
