import type { JobStatus } from "../api/types";

export type MockOutcome = "plan" | "failed" | "invalid";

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

/**
 * Mock-only triggers, keyed on the seconds part of the goal time: :02 fails the job, :03 is
 * rejected with a 422, and any other goal gets the precomputed plan, whatever the goal.
 */
export function mockOutcome(goalSeconds: number): MockOutcome {
  switch (goalSeconds % 60) {
    case 2:
      return "failed";
    case 3:
      return "invalid";
    default:
      return "plan";
  }
}
