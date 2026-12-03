import type { EventSummary, PlanResult, Strata } from "../api/types";
import notQualifiedJson from "./sample_plan_not_qualified.json";
import run10kNotQualifiedJson from "./sample_plan_run_10k_not_qualified.json";
import run10kJson from "./sample_plan_run_10k.json";
import runHalfNotQualifiedJson from "./sample_plan_run_half_marathon_not_qualified.json";
import runHalfJson from "./sample_plan_run_half_marathon.json";
import runMarathonNotQualifiedJson from "./sample_plan_run_marathon_not_qualified.json";
import runMarathonJson from "./sample_plan_run_marathon.json";
import qualifiedJson from "./sample_plan.json";

// The field behind every race of the real API's fixture: made-up results, said so.
const SYNTHETIC_FIELD = {
  field_source: "synthetic fixture — not real data",
  field_synthetic: true,
  field_races: 1,
  field_years: "2025",
};

// Mirrors every event of a freshly built events fixture, in the order the real API
// lists them with `?all=true` (generic races first, by total race distance), so one end-to-end test runs on
// both. By default the API, and the mock, list only the generic ones.
export const MOCK_EVENTS: EventSummary[] = [
  {
    id: "10k",
    name: "10 km",
    event_type: "10k",
    location: "",
    sports: ["run"],
    generic: true,
    ...SYNTHETIC_FIELD,
  },
  {
    id: "half_marathon",
    name: "Half marathon",
    event_type: "half_marathon",
    location: "",
    sports: ["run"],
    generic: true,
    ...SYNTHETIC_FIELD,
  },
  {
    id: "marathon",
    name: "Marathon",
    event_type: "marathon",
    location: "",
    sports: ["run"],
    generic: true,
    ...SYNTHETIC_FIELD,
  },
  {
    id: "ironman_70_3",
    name: "70.3 triathlon",
    event_type: "ironman_70_3",
    location: "",
    sports: ["swim", "bike", "run"],
    generic: true,
    ...SYNTHETIC_FIELD,
  },
  {
    id: "synthetic-10k",
    name: "Synthetic 10K (not a real race)",
    event_type: "10k",
    location: "Nowhere",
    sports: ["run"],
    generic: false,
    ...SYNTHETIC_FIELD,
  },
  {
    id: "synthetic-703",
    name: "Synthetic 70.3 (not a real race)",
    event_type: "ironman_70_3",
    location: "Nowhere",
    sports: ["swim", "bike", "run"],
    generic: false,
    ...SYNTHETIC_FIELD,
  },
  {
    id: "synthetic-half-marathon",
    name: "Synthetic Half Marathon (not a real race)",
    event_type: "half_marathon",
    location: "Nowhere",
    sports: ["run"],
    generic: false,
    ...SYNTHETIC_FIELD,
  },
  {
    id: "synthetic-marathon",
    name: "Synthetic Marathon (not a real race)",
    event_type: "marathon",
    location: "Nowhere",
    sports: ["run"],
    generic: false,
    ...SYNTHETIC_FIELD,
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

// contract.test.ts validates every sample plan file against PlanResultOut, which proves
// these casts.
export const SAMPLE_PLAN = qualifiedJson as PlanResult;
export const SAMPLE_PLAN_NOT_QUALIFIED = notQualifiedJson as PlanResult;

/** A sample plan in both outcomes, re-anchored to the goal by `anchorResult`. */
export interface SamplePlans {
  qualified: PlanResult;
  notQualified: PlanResult;
}

/** The 70.3 sample plans: swim, bike, run and bricks. */
export const TRIATHLON_PLANS: SamplePlans = {
  qualified: SAMPLE_PLAN,
  notQualified: SAMPLE_PLAN_NOT_QUALIFIED,
};

/** Running-only sample plans, by event type: one runner, each distance's volume and long run. */
export const RUNNING_PLANS: Readonly<Record<string, SamplePlans>> = {
  "10k": {
    qualified: run10kJson as PlanResult,
    notQualified: run10kNotQualifiedJson as PlanResult,
  },
  half_marathon: {
    qualified: runHalfJson as PlanResult,
    notQualified: runHalfNotQualifiedJson as PlanResult,
  },
  marathon: {
    qualified: runMarathonJson as PlanResult,
    notQualified: runMarathonNotQualifiedJson as PlanResult,
  },
};

/**
 * The sample plans the mock serves for an event, chosen by the event's sports: a
 * running-only event gets the running plans for its distance, any other the 70.3 plans.
 */
export function samplePlansFor(event: EventSummary): SamplePlans {
  const runningOnly = event.sports.length === 1 && event.sports[0] === "run";
  if (!runningOnly) return TRIATHLON_PLANS;
  const plans = RUNNING_PLANS[event.event_type];
  if (!plans) throw new Error(`mock: no running sample plan for event type '${event.event_type}'`);
  return plans;
}
