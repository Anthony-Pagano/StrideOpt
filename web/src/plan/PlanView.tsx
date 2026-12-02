import type { PlanResult } from "../api/types";

/** Placeholder; the plan view task replaces the body but keeps the heading. */
export function PlanView({ jobId, result }: { jobId: string; result: PlanResult }) {
  return (
    <section data-job-id={jobId} data-qualified={result.qualified}>
      <h1 className="text-xl font-semibold">Your plan</h1>
    </section>
  );
}
