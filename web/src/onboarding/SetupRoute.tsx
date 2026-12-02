import { Navigate, useParams } from "react-router";
import { AthleteStep } from "./steps/AthleteStep";
import { BenchmarksStep } from "./steps/BenchmarksStep";
import { DatesStep } from "./steps/DatesStep";
import { GoalStep } from "./steps/GoalStep";
import { HoursStep } from "./steps/HoursStep";
import { RecentStep } from "./steps/RecentStep";
import { ReviewStep } from "./steps/ReviewStep";
import { firstIncompleteStep, STEPS, useWizard, type StepId } from "./state";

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
    case "benchmarks":
      return <BenchmarksStep />;
    case "recent":
      return <RecentStep />;
    case "review":
      return <ReviewStep />;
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
