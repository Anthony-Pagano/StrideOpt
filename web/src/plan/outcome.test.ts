import { describe, expect, it } from "vitest";
import { SAMPLE_PLAN, SAMPLE_PLAN_NOT_QUALIFIED } from "../test/samplePlans";
import { headline } from "./outcome";

describe("headline", () => {
  it("qualified", () => {
    const r = headline({ ...SAMPLE_PLAN, goal_seconds: 25200, predicted_finish_seconds: 25080 });
    expect(r.text).toBe("On track: predicted 6:58 vs goal 7:00");
    expect(r.qualified).toBe(true);
  });
  it("not qualified, minutes over", () => {
    const r = headline({
      ...SAMPLE_PLAN_NOT_QUALIFIED,
      goal_seconds: 25200,
      predicted_finish_seconds: 25380,
      miss_seconds: 180,
    });
    expect(r.text).toBe("No plan reaches 7:00. Closest: 7:03 (3 min over).");
    expect(r.qualified).toBe(false);
  });
  it("not qualified, under a minute over", () => {
    const r = headline({
      ...SAMPLE_PLAN_NOT_QUALIFIED,
      goal_seconds: 25200,
      predicted_finish_seconds: 25220,
      miss_seconds: 20,
    });
    expect(r.text).toBe("No plan reaches 7:00. Closest: 7:00:20 (20 s over).");
  });
});
