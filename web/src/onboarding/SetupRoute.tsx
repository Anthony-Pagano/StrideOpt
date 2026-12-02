import { Navigate, useParams } from "react-router";
import { AthleteStep } from "./steps/AthleteStep";
import { DatesStep } from "./steps/DatesStep";
import { GoalStep } from "./steps/GoalStep";
import { HoursStep } from "./steps/HoursStep";
import { firstIncompleteStep, STEPS, useWizard, type StepId } from "./state";

// Task 6 replaces these with the real benchmarks, recent and review steps.
const PLACEHOLDER_TITLES: Record<"benchmarks" | "recent" | "review", string> = {
  benchmarks: "Benchmarks",
  recent: "Recent training",
  review: "Review",
};

function isStepId(s: string | undefined): s is StepId {
  return STEPS.some((id) => id === s);
}

function StepScreen({ step }: { step: StepId }) {
  switch (step) {
    case "goal":
      return <GoalStep />;
    case "dates":
      return <DatesStep />;
    case "hours":
      return <HoursStep />;
    case "athlete":
      return <AthleteStep />;
    default:
      return (
        <h1 className="p-4 text-2xl font-semibold">
          {PLACEHOLDER_TITLES[step]}
        </h1>
      );
  }
}

/** Picks the step from `:step`; sends the user to the first incomplete step if they skipped ahead. */
export function SetupRoute() {
  const { step } = useParams();
  const { data } = useWizard();
  const first = firstIncompleteStep(data);
  if (!isStepId(step) || STEPS.indexOf(step) > STEPS.indexOf(first)) {
    return <Navigate to={`/setup/${first}`} replace />;
  }
  return <StepScreen step={step} />;
}
