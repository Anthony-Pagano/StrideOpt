import { useEffect, useRef, type ReactNode } from "react";
import { useNavigate } from "react-router";
import { useCreatePlan } from "../api/queries";
import { buildProfile } from "../onboarding/profile";
import { firstIncompleteStep, isComplete, useWizard } from "../onboarding/state";
import { ErrorAlert } from "../ui/ErrorAlert";

/**
 * "We couldn't build a plan": the reason, anything else (an alert, other actions), and "Try
 * again" when `onTryAgain` is given.
 */
export function FailedView({
  error,
  onTryAgain,
  busy = false,
  children,
}: {
  error: string | null;
  onTryAgain?: () => void;
  busy?: boolean;
  children?: ReactNode;
}) {
  const headingRef = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    headingRef.current?.focus();
  }, []);

  return (
    <section className="space-y-4">
      <h1 ref={headingRef} tabIndex={-1} className="text-xl font-semibold">
        We couldn't build a plan
      </h1>
      {error !== null && <p>{error}</p>}
      {children}
      {onTryAgain ? (
        <button
          type="button"
          onClick={onTryAgain}
          disabled={busy}
          className="rounded bg-blue-700 px-4 py-2 text-white disabled:opacity-50"
        >
          Try again
        </button>
      ) : null}
    </section>
  );
}

/** A failed job (jobs mode): "Try again" creates a new job from the wizard's answers. */
export function FailedScreen({ error }: { error: string | null }) {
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
    <FailedView error={error} onTryAgain={tryAgain} busy={create.isPending}>
      {create.isError && <ErrorAlert error={create.error} />}
    </FailedView>
  );
}
