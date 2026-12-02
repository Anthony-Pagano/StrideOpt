import type { JobStatus, PlanResult } from "../api/types";

export type MockOutcome = "qualified" | "not_qualified" | "failed" | "invalid";

function round3(n: number): number {
  return Math.round(n * 1000) / 1000;
}

/**
 * A job's status by time since creation: queued, running to 0.6, a simulated
 * retry that drops to 0.1, running to 1.0, then done at 6 s.
 */
export function mockTimeline(elapsedMs: number): {
  status: JobStatus["status"];
  progress: number;
} {
  if (elapsedMs < 500) return { status: "queued", progress: 0 };
  if (elapsedMs < 2500) {
    return { status: "running", progress: round3((0.6 * (elapsedMs - 500)) / 2000) };
  }
  if (elapsedMs < 3000) return { status: "running", progress: 0.1 };
  if (elapsedMs < 6000) {
    return { status: "running", progress: round3(0.1 + (0.9 * (elapsedMs - 3000)) / 3000) };
  }
  return { status: "done", progress: 1 };
}

/** Mock-only triggers, keyed on the seconds part of the goal time. */
export function mockOutcome(goalSeconds: number): MockOutcome {
  switch (goalSeconds % 60) {
    case 1:
      return "not_qualified";
    case 2:
      return "failed";
    case 3:
      return "invalid";
    default:
      return "qualified";
  }
}

/**
 * Re-anchors a fixture to the requested goal. Predicted is goal - 120 s when
 * qualified, goal + 180 s otherwise. Splits are scaled to sum to the predicted
 * time, the run split absorbing the rounding. Days and weeks are unchanged.
 */
export function anchorResult(
  fixture: PlanResult,
  goalSeconds: number,
  outcome: "qualified" | "not_qualified",
): PlanResult {
  const qualified = outcome === "qualified";
  const predicted = qualified ? goalSeconds - 120 : goalSeconds + 180;

  const entries = Object.entries(fixture.predicted_splits);
  const total = entries.reduce((sum, [, v]) => sum + v, 0);
  const factor = total > 0 ? predicted / total : 0;
  const absorber = "run" in fixture.predicted_splits ? "run" : entries.at(-1)?.[0];
  const splits: Record<string, number> = {};
  let assigned = 0;
  for (const [key, value] of entries) {
    if (key === absorber) continue;
    splits[key] = Math.round(value * factor);
    assigned += splits[key];
  }
  if (absorber !== undefined) splits[absorber] = predicted - assigned;

  const result = structuredClone(fixture);
  return {
    ...result,
    qualified,
    goal_seconds: goalSeconds,
    predicted_finish_seconds: predicted,
    miss_seconds: qualified ? null : 180,
    baseline_finish_seconds:
      predicted + (fixture.baseline_finish_seconds - fixture.predicted_finish_seconds),
    predicted_splits: Object.fromEntries(
      entries.map(([key]) => [key, splits[key] ?? 0]),
    ),
  };
}
