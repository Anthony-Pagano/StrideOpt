import type { EventSummary, PlanResult, Strata } from "../api/types";
import notQualifiedJson from "./sample_plan_not_qualified.json";
import qualifiedJson from "./sample_plan.json";

// Mirrors the real API's synthetic events fixture, so one end-to-end test runs on both.
export const MOCK_EVENTS: EventSummary[] = [
  {
    id: "synthetic-703",
    name: "Synthetic 70.3 (not a real race)",
    event_type: "ironman_70_3",
    location: "Nowhere",
    sports: ["swim", "bike", "run"],
  },
  {
    id: "synthetic-marathon",
    name: "Synthetic Marathon (not a real race)",
    event_type: "marathon",
    location: "Nowhere",
    sports: ["run"],
  },
];

export const MOCK_STRATA: Strata = {
  genders: ["male", "female"],
  age_groups: [
    "18-24",
    "25-29",
    "30-34",
    "35-39",
    "40-44",
    "45-49",
    "50-54",
    "55-59",
    "60-64",
    "65-69",
    "70+",
  ],
};

// contract.test.ts validates both files against PlanResultOut, which proves these casts.
export const SAMPLE_PLAN = qualifiedJson as PlanResult;
export const SAMPLE_PLAN_NOT_QUALIFIED = notQualifiedJson as PlanResult;
