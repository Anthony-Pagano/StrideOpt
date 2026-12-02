import { useEffect, useRef } from "react";
import { useNavigate } from "react-router";
import { useCreatePlan } from "../api/queries";
import { buildProfile } from "../onboarding/profile";
import { firstIncompleteStep, isComplete, useWizard } from "../onboarding/state";
import { ErrorAlert } from "../ui/ErrorAlert";

export function FailedScreen({ error }: { error: string | null }) {
  const headingRef = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    headingRef.current?.focus();
  }, []);
  const navigate = useNavigate();
  const { data } = useWizard();
  const create = useCreatePlan();

  function tryAgain() {
    if (firstIncompleteStep(data) === "review" && isComplete(data)) {
      create.mutate(buildProfile(data), {
        onSuccess: (job) => {
          void navigate(`/plans/${job.job_id}`);
        },
      });
    } else {
      void navigate("/setup/goal");
    }
  }

  return (
    <section className="space-y-4">
      <h1 ref={headingRef} tabIndex={-1} className="text-xl font-semibold">
        We couldn't build a plan
      </h1>
      {error !== null && <p>{error}</p>}
      {create.isError && <ErrorAlert error={create.error} />}
      <button
        type="button"
        onClick={tryAgain}
        disabled={create.isPending}
        className="rounded bg-blue-700 px-4 py-2 text-white disabled:opacity-50"
      >
        Try again
      </button>
    </section>
  );
}
