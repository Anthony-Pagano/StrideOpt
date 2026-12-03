// Validates the fixtures and every mock response against the committed OpenAPI
// snapshot, so a contract change makes the mock fail loudly.
import Ajv2020 from "ajv/dist/2020";
import addFormats from "ajv-formats";
import { beforeEach, describe, expect, it } from "vitest";
import openapi from "../../openapi.json";
import { apiBaseUrl } from "../api/client";
import type { Profile } from "../api/types";
import { createHandlers } from "./handlers";
import notQualifiedJson from "./sample_plan_not_qualified.json";
import run10kNotQualifiedJson from "./sample_plan_run_10k_not_qualified.json";
import run10kJson from "./sample_plan_run_10k.json";
import runHalfNotQualifiedJson from "./sample_plan_run_half_marathon_not_qualified.json";
import runHalfJson from "./sample_plan_run_half_marathon.json";
import runMarathonNotQualifiedJson from "./sample_plan_run_marathon_not_qualified.json";
import runMarathonJson from "./sample_plan_run_marathon.json";
import qualifiedJson from "./sample_plan.json";
import { mockServer } from "./server";

const SPEC_ID = "https://strideopt.invalid/openapi.json";
const BASE = apiBaseUrl();

const ajv = new Ajv2020({ strict: false, allErrors: true });
addFormats(ajv);
ajv.addSchema({ ...openapi, $id: SPEC_ID });

// The API sends a string `detail` for every error, though the OpenAPI document
// declares 422 bodies as a list (HTTPValidationError): the known exemption.
const validateErrorBody = ajv.compile({
  type: "object",
  properties: { detail: { type: "string" } },
  required: ["detail"],
  additionalProperties: false,
});

function ref(name: string): { $ref: string } {
  return { $ref: `${SPEC_ID}#/components/schemas/${name}` };
}

function expectValid(schema: object, data: unknown): void {
  const validate = ajv.compile(schema);
  const ok = validate(data);
  expect(validate.errors ?? []).toEqual([]);
  expect(ok).toBe(true);
}

function expectErrorBody(data: unknown): void {
  const ok = validateErrorBody(data);
  expect(validateErrorBody.errors ?? []).toEqual([]);
  expect(ok).toBe(true);
}

function profile(goalSeconds: number): Profile {
  return {
    goal_event_id: "ironman_70_3",
    goal_time_seconds: goalSeconds,
    block_start_date: "2027-01-04",
    race_date: "2027-04-25",
    weekly_hours_ceiling: 10,
    gender: "female",
    age_group: "35-39",
    benchmarks: {
      bike: { ftp_watts: 250, twenty_min_power_watts: null },
      run: { five_k_seconds: 1260, ten_k_seconds: null },
      swim: { css_400_seconds: 400, css_200_seconds: 190 },
    },
    recent_weekly_hours: { swim: 1.5, bike: 4, run: 3 },
  };
}

let clock = 0;

beforeEach(() => {
  clock = 1_000_000;
  mockServer.use(...createHandlers({ baseUrl: BASE, now: () => clock }));
});

async function post(body: unknown): Promise<Response> {
  return fetch(`${BASE}/api/plans`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

async function createJob(goalSeconds: number): Promise<string> {
  const res = await post(profile(goalSeconds));
  expect(res.status).toBe(202);
  const body: unknown = await res.json();
  expectValid(ref("JobCreated"), body);
  return (body as { job_id: string }).job_id;
}

describe("fixtures", () => {
  // Every sample plan file the mock serves; data.ts imports the same files.
  it.each([
    ["sample_plan.json", qualifiedJson],
    ["sample_plan_not_qualified.json", notQualifiedJson],
    ["sample_plan_run_10k.json", run10kJson],
    ["sample_plan_run_10k_not_qualified.json", run10kNotQualifiedJson],
    ["sample_plan_run_half_marathon.json", runHalfJson],
    ["sample_plan_run_half_marathon_not_qualified.json", runHalfNotQualifiedJson],
    ["sample_plan_run_marathon.json", runMarathonJson],
    ["sample_plan_run_marathon_not_qualified.json", runMarathonNotQualifiedJson],
  ])("%s validates as PlanResultOut", (_name, fixture) => {
    expectValid(ref("PlanResultOut"), fixture);
  });

  it("the test profile validates as ProfileRequest", () => {
    expectValid(ref("ProfileRequest"), profile(25200));
  });
});

describe("handlers", () => {
  it("GET /api/health validates as HealthOut", async () => {
    const res = await fetch(`${BASE}/api/health`);
    expect(res.status).toBe(200);
    expectValid(ref("HealthOut"), await res.json());
  });

  it.each(["", "?all=true"])("GET /api/events%s validates as EventOut[]", async (query) => {
    const res = await fetch(`${BASE}/api/events${query}`);
    expect(res.status).toBe(200);
    expectValid({ type: "array", items: ref("EventOut") }, await res.json());
  });

  it("GET /api/events/{id}/strata validates as StrataOut", async () => {
    const res = await fetch(`${BASE}/api/events/ironman_70_3/strata`);
    expect(res.status).toBe(200);
    expectValid(ref("StrataOut"), await res.json());
  });

  it("POST /api/plans gives 202 JobCreated", async () => {
    await createJob(25200);
  });

  it.each([25200, 25201, 25202])(
    "GET /api/plans/{id} validates as JobStatusOut at every stage (goal %i)",
    async (goal) => {
      const id = await createJob(goal);
      const start = clock;
      const statuses: string[] = [];
      for (const elapsed of [0, 1000, 2400, 2700, 4000, 6000, 60_000]) {
        clock = start + elapsed;
        const res = await fetch(`${BASE}/api/plans/${id}`);
        expect(res.status).toBe(200);
        const body: unknown = await res.json();
        expectValid(ref("JobStatusOut"), body);
        statuses.push((body as { status: string }).status);
      }
      expect(statuses.at(-1)).toBe(goal === 25202 ? "failed" : "done");
    },
  );

  it.each([
    ["ironman_70_3", 25200],
    ["marathon", 14401],
    ["10k", 3000],
  ])("a done job's result for %s (goal %i) validates as PlanResultOut", async (eventId, goal) => {
    const res = await post({ ...profile(goal), goal_event_id: eventId });
    expect(res.status).toBe(202);
    const id = ((await res.json()) as { job_id: string }).job_id;
    clock += 6000;
    const body = (await (await fetch(`${BASE}/api/plans/${id}`)).json()) as { result: unknown };
    expect(body.result).not.toBeNull();
    expectValid(ref("PlanResultOut"), body.result);
  });

  it.each([
    ["unknown job", "/api/plans/nope"],
    ["unknown job CSV", "/api/plans/nope/export.csv"],
    ["unknown job ICS", "/api/plans/nope/export.ics"],
    ["unknown event strata", "/api/events/nope/strata"],
  ])("404 for %s is {detail: string}", async (_name, path) => {
    const res = await fetch(`${BASE}${path}`);
    expect(res.status).toBe(404);
    expectErrorBody(await res.json());
  });

  it.each(["csv", "ics"])("409 for an unfinished %s export is {detail: string}", async (kind) => {
    const id = await createJob(25200);
    const res = await fetch(`${BASE}/api/plans/${id}/export.${kind}`);
    expect(res.status).toBe(409);
    expectErrorBody(await res.json());
  });

  it("422 for a :03 goal is {detail: string}", async () => {
    const res = await post(profile(25203));
    expect(res.status).toBe(422);
    expectErrorBody(await res.json());
  });

  it("422 for an unknown event is {detail: string}", async () => {
    const res = await post({ ...profile(25200), goal_event_id: "nope" });
    expect(res.status).toBe(422);
    expectErrorBody(await res.json());
  });
});
