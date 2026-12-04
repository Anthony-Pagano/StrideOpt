import { ApiError } from "../api/client";
import type { CapField } from "../api/types";
import type { StepId } from "../onboarding/state";

/**
 * Where a failed `POST /api/plans/run` is shown: `form`, a validation 422, on the review form as
 * a job request's 422 is; `step`, a deployment's cap on block length or weekly hours, on the step
 * that sets it (the one the 422's `field` names); `infeasible`, no feasible schedule, on the
 * failed screen with a way back to the answers (the same answers would fail again); `timeout`, a
 * 504 (the API's run timeout or Vercel's), on the failed screen with both "Try again" and a way
 * back to the answers (the same answers will likely time out again); `failed`, anything else
 * (busy, rate limited, server or network error), on the failed screen with "Try again".
 */
export type RunFailure =
  | { kind: "form" }
  | { kind: "step"; step: StepId }
  | { kind: "infeasible" }
  | { kind: "timeout" }
  | { kind: "failed" };

const NO_FEASIBLE = "no feasible schedule";

// A cap refusal names its input in `field`; the caps themselves are the deployment's, never the
// app's. The sentence prefixes are a fallback for an API that sends no `field`.
const CAP_STEPS: { field: CapField; prefix: string; step: StepId }[] = [
  { field: "block_weeks", prefix: "blocks longer than ", step: "dates" },
  { field: "weekly_hours", prefix: "weekly hours above ", step: "hours" },
];

export function classifyRunError(error: unknown): RunFailure {
  if (error instanceof ApiError && error.status === 504) return { kind: "timeout" };
  if (!(error instanceof ApiError) || error.status !== 422) return { kind: "failed" };
  const { field, message } = error;
  const cap =
    field !== undefined
      ? CAP_STEPS.find((c) => c.field === field)
      : CAP_STEPS.find((c) => message.startsWith(c.prefix));
  if (cap) return { kind: "step", step: cap.step };
  return message.startsWith(NO_FEASIBLE) ? { kind: "infeasible" } : { kind: "form" };
}
