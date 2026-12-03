import type { PlanResult } from "../api/types";
import notQualifiedJson from "./sample_plan_not_qualified.json";
import qualifiedJson from "./sample_plan.json";

// Hand-made 70.3 plans with round numbers for the unit tests (`npm run test:fixtures`
// regenerates them); the mock API serves the optimiser's precomputed plans instead.
// contract.test.ts validates both files against PlanResultOut, which proves these casts.
export const SAMPLE_PLAN = qualifiedJson as PlanResult;
export const SAMPLE_PLAN_NOT_QUALIFIED = notQualifiedJson as PlanResult;
