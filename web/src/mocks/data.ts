import type { EventSummary, PlanResult, Strata } from "../api/types";
import halfMarathonJson from "../demo/plans/half_marathon.json";
import ironman703Json from "../demo/plans/ironman_70_3.json";
import marathonJson from "../demo/plans/marathon.json";
import tenKJson from "../demo/plans/10k.json";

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

/**
 * The optimiser's own plans for the demo's sample athletes, by event type: computed offline
 * at the API's default ε scale and mapped as the API maps them, by
 * `scripts/make_demo_plans.py` (repository root). contract.test.ts validates every file
 * against PlanResultOut, which proves these casts.
 */
export const DEMO_PLANS: Readonly<Record<string, PlanResult>> = {
  "10k": tenKJson as PlanResult,
  half_marathon: halfMarathonJson as PlanResult,
  marathon: marathonJson as PlanResult,
  ironman_70_3: ironman703Json as PlanResult,
};

/** The precomputed plan the mock serves for an event: the one for its distance (event type). */
export function demoPlanFor(event: EventSummary): PlanResult {
  const plan = DEMO_PLANS[event.event_type];
  if (!plan) throw new Error(`mock: no precomputed plan for event type '${event.event_type}'`);
  return plan;
}
