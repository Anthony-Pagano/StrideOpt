import { useOutletContext } from "react-router";
import type { PlanResult } from "../api/types";

/** What a plan page passes to its nested routes (workout detail), from a job or a stored plan. */
export interface PlanOutletContext {
  planId: string;
  result: PlanResult;
}

export function usePlanOutlet(): PlanOutletContext {
  return useOutletContext<PlanOutletContext>();
}
