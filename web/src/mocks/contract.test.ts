// Validates the fixtures and every mock response against the committed OpenAPI
// snapshot, so a contract change makes the mock fail loudly.
import Ajv2020 from "ajv/dist/2020";
import addFormats from "ajv-formats";
import { beforeEach, describe, expect, it } from "vitest";
import openapi from "../../openapi.json";
import { apiBaseUrl } from "../api/client";
import type { Profile } from "../api/types";
import athletesJson from "../demo/athletes.json";
import halfMarathonJson from "../demo/plans/half_marathon.json";
import ironman703Json from "../demo/plans/ironman_70_3.json";
import marathonJson from "../demo/plans/marathon.json";
import tenKJson from "../demo/plans/10k.json";
import notQualifiedJson from "../test/sample_plan_not_qualified.json";
import qualifiedJson from "../test/sample_plan.json";
import { createHandlers } from "./handlers";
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
  // Every precomputed plan the mock serves (data.ts imports the same files) and the
  // hand-made plans the unit tests use (src/test/samplePlans.ts).
  it.each([
    ["demo/plans/10k.json", tenKJson],
    ["demo/plans/half_marathon.json", halfMarathonJson],
    ["demo/plans/marathon.json", marathonJson],
    ["demo/plans/ironman_70_3.json", ironman703Json],
    ["test/sample_plan.json", qualifiedJson],
    ["test/sample_plan_not_qualified.json", notQualifiedJson],
  ])("%s validates as PlanResultOut", (_name, fixture) => {
    expectValid(ref("PlanResultOut"), fixture);
  });

  it.each(Object.entries(athletesJson))(
    "the sample athlete for %s validates as ProfileRequest",
    (_id, athlete) => {
      expectValid(ref("ProfileRequest"), athlete);
    },
  );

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

  describe("sync mode", () => {
    type Operation = {
      requestBody: { content: Record<string, { schema: object }> };
      responses: Record<string, { content?: Record<string, { schema?: object }> }>;
    };
    const paths = openapi.paths as unknown as Record<string, { post: Operation }>;

    function operation(path: string): Operation {
      const op = paths[path]?.post;
      if (!op) throw new Error(`openapi.json has no POST ${path}`);
      return op;
    }

    async function postJson(path: string, body: unknown): Promise<Response> {
      return fetch(`${BASE}${path}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
    }

    it("the run request is the declared body: ProfileRequest", () => {
      const schema = operation("/api/plans/run").requestBody.content["application/json"]?.schema;
      expect(schema).toEqual({ $ref: "#/components/schemas/ProfileRequest" });
    });

    it.each([
      ["ironman_70_3", 25200],
      ["marathon", 14401],
      ["synthetic-10k", 3000],
    ])("POST /api/plans/run for %s (goal %i) validates as its declared 200, PlanRunOut", async (eventId, goal) => {
      const ok = operation("/api/plans/run").responses["200"];
      const declared = ok?.content?.["application/json"]?.schema;
      expect(declared).toEqual({ $ref: "#/components/schemas/PlanRunOut" });
      const res = await postJson("/api/plans/run", { ...profile(goal), goal_event_id: eventId });
      expect(res.status).toBe(200);
      expectValid(ref("PlanRunOut"), await res.json());
    });

    it.each([
      ["no feasible schedule (:02)", 25202],
      ["validation (:03)", 25203],
    ])("422 for %s is {detail: string}", async (_name, goal) => {
      const res = await postJson("/api/plans/run", profile(goal));
      expect(res.status).toBe(422);
      expectErrorBody(await res.json());
    });

    it.each([
      ["csv", "text/csv"],
      ["ics", "text/calendar"],
    ])("POST /api/exports/plan.%s takes a PlanResultOut and answers its declared %s", async (kind, type) => {
      const op = operation(`/api/exports/plan.${kind}`);
      expect(op.requestBody.content["application/json"]?.schema).toEqual({
        $ref: "#/components/schemas/PlanResultOut",
      });
      expect(Object.keys(op.responses["200"]?.content ?? {})).toEqual([type]);
      const run = await postJson("/api/plans/run", profile(25200));
      const { result } = (await run.json()) as { result: unknown };
      expectValid(ref("PlanResultOut"), result);
      const res = await postJson(`/api/exports/plan.${kind}`, result);
      expect(res.status).toBe(200);
      expect(res.headers.get("Content-Type")?.split(";")[0]).toBe(type);
    });

    it("422 for an export of something that is not a plan is {detail: string}", async () => {
      const res = await postJson("/api/exports/plan.csv", { nope: true });
      expect(res.status).toBe(422);
      expectErrorBody(await res.json());
    });
  });
});
