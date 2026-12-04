import type { components } from "./schema";

type Schemas = components["schemas"];

export type Profile = Schemas["ProfileRequest"];
export type PlanResult = Schemas["PlanResultOut"];
export type Day = Schemas["DayOut"];
export type Segment = Schemas["SegmentOut"];
export type JobStatus = Schemas["JobStatusOut"];
export type JobCreated = Schemas["JobCreated"];
export type PlanRun = Schemas["PlanRunOut"];
export type EventSummary = Schemas["EventOut"];
export type Strata = Schemas["StrataOut"];
export type WeekSummary = Schemas["WeekOut"];
export type Provenance = Schemas["ProvenanceOut"];
export type FieldUsed = Schemas["FieldUsedOut"];
/** The input a deployment's cap refuses, named in a `POST /api/plans/run` 422. */
export type CapField = NonNullable<Schemas["RunRefusalOut"]["field"]>;

export type Sport = Day["sport"];
