import { describe, expect, it } from "vitest";
import { buildProfile } from "./profile";
import type { WizardData } from "./state";

const base: Required<WizardData> = {
  goal: { eventId: "synthetic-703", goalSeconds: 25200 },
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

describe("buildProfile", () => {
  it("70.3 full profile maps to the §6 example body", () => {
    expect(buildProfile(base)).toEqual({
      goal_event_id: "synthetic-703",
      goal_time_seconds: 25200,
      block_start_date: "2027-01-04",
      race_date: "2027-04-25",
      weekly_hours_ceiling: 10,
      gender: "male",
      age_group: "30-34",
      benchmarks: {
        bike: { ftp_watts: 250, twenty_min_power_watts: null },
        run: { five_k_seconds: 1260, ten_k_seconds: null },
        swim: { css_400_seconds: 400, css_200_seconds: 190 },
      },
      recent_weekly_hours: { swim: 1.5, bike: 4.0, run: 3.0 },
    });
  });

  it("run-only event sends bike: null, swim: null and 0 recent hours for both", () => {
    const p = buildProfile({
      ...base,
      goal: { eventId: "synthetic-marathon", goalSeconds: 12000 },
      benchmarks: { run: { kind: "10k", seconds: 2700 } },
      recent: { run: 5 },
    });
    expect(p.benchmarks.bike).toBeNull();
    expect(p.benchmarks.swim).toBeNull();
    expect(p.benchmarks.run).toEqual({
      five_k_seconds: null,
      ten_k_seconds: 2700,
    });
    expect(p.recent_weekly_hours).toEqual({ swim: 0, bike: 0, run: 5 });
  });

  it("'I don't have this' on bike sends bike: null", () => {
    const p = buildProfile({
      ...base,
      benchmarks: { ...base.benchmarks, bike: null },
    });
    expect(p.benchmarks.bike).toBeNull();
  });

  it("20-minute power sends ftp_watts: null", () => {
    const p = buildProfile({
      ...base,
      benchmarks: {
        ...base.benchmarks,
        bike: { kind: "twenty_min", watts: 260 },
      },
    });
    expect(p.benchmarks.bike).toEqual({
      ftp_watts: null,
      twenty_min_power_watts: 260,
    });
  });
});
