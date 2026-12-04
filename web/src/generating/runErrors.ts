import { ApiError } from "../api/client";
import type { StepId } from "../onboarding/state";

/**
 * Where a failed `POST /api/plans/run` is shown: `form`, a validation 422, on the review form as
 * a job request's 422 is; `step`, a deployment's cap on block length or weekly hours, on the step
 * that sets it; `infeasible`, no feasible schedule, on the failed screen with a way back to the
 * answers (the same answers would fail again); `failed`, anything else (busy, rate limited,
 * timeout, server or network error), on the failed screen with "Try again".
 */
export type RunFailure =
  | { kind: "form" }
  | { kind: "step"; step: StepId }
  | { kind: "infeasible" }
  | { kind: "failed" };

const NO_FEASIBLE = "no feasible schedule";

// The API's one-sentence cap refusals; the caps themselves are the deployment's, never the app's.
const CAP_STEPS: { prefix: string; step: StepId }[] = [
  { prefix: "blocks longer than ", step: "dates" },
  { prefix: "weekly hours above ", step: "hours" },
];

export function classifyRunError(error: unknown): RunFailure {
  if (!(error instanceof ApiError) || error.status !== 422) return { kind: "failed" };
  if (error.message.startsWith(NO_FEASIBLE)) return { kind: "infeasible" };
  const cap = CAP_STEPS.find((c) => error.message.startsWith(c.prefix));
  return cap ? { kind: "step", step: cap.step } : { kind: "form" };
}
