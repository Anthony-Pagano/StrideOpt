import { afterEach, describe, expect, it, vi } from "vitest";
import openapi from "../../openapi.json";
import type { PlanResult, PlanRun } from "../api/types";
import { SAMPLE_PLAN } from "../test/samplePlans";
import {
  clearPlansInMemory,
  findPlan,
  MAX_STORED_PLANS,
  savePlan,
  STORAGE_KEY,
  STORED_PLAN_SCHEMA_SHA256,
  STORED_PLAN_VERSION,
} from "./planStore";

const RUN: PlanRun = { goal_event_id: "ironman_70_3", result: SAMPLE_PLAN };

function storedIds(): string[] {
  const raw = localStorage.getItem(STORAGE_KEY);
  return raw === null ? [] : (JSON.parse(raw) as { id: string }[]).map((e) => e.id);
}

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
  clearPlansInMemory();
});

describe("planStore", () => {
  it("keeps a plan under a new id with its race and when it was made", () => {
    const { id, persisted } = savePlan(RUN, new Date("2026-12-04T10:00:00Z"));
    expect(persisted).toBe(true);
    expect(id).toMatch(/^[0-9a-f-]{36}$/);
    expect(findPlan(id)).toEqual({
      plan: {
        goal_event_id: "ironman_70_3",
        result: SAMPLE_PLAN,
        created_at: "2026-12-04T10:00:00.000Z",
      },
      persisted: true,
    });
    expect(savePlan(RUN).id).not.toBe(id);
  });

  it("finds nothing for an unknown id", () => {
    savePlan(RUN);
    expect(findPlan("nope")).toBeUndefined();
  });

  it(`keeps the ${String(MAX_STORED_PLANS)} most recent plans and drops the oldest`, () => {
    const ids = Array.from({ length: MAX_STORED_PLANS + 2 }, () => savePlan(RUN).id);
    expect(storedIds()).toEqual(ids.slice(2).reverse());
    expect(findPlan(ids[0] ?? "")).toBeUndefined();
    expect(findPlan(ids[1] ?? "")).toBeUndefined();
    expect(findPlan(ids[2] ?? "")?.persisted).toBe(true);
    expect(findPlan(ids.at(-1) ?? "")?.persisted).toBe(true);
  });

  it("when storage is full, drops older plans to make room for the new one", () => {
    const older = [savePlan(RUN).id, savePlan(RUN).id, savePlan(RUN).id];
    const setItem = Storage.prototype.setItem.bind(localStorage);
    // Room for two plans at most.
    vi.spyOn(Storage.prototype, "setItem").mockImplementation((key: string, value: string) => {
      if ((JSON.parse(value) as unknown[]).length > 2) {
        throw new DOMException("full", "QuotaExceededError");
      }
      setItem(key, value);
    });
    const { id, persisted } = savePlan(RUN);
    expect(persisted).toBe(true);
    expect(storedIds()).toEqual([id, older[2]]);
  });

  it("keeps the plan in memory when storage cannot be written", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("denied", "SecurityError");
    });
    const { id, persisted } = savePlan(RUN);
    expect(persisted).toBe(false);
    expect(findPlan(id)).toMatchObject({ plan: { result: SAMPLE_PLAN }, persisted: false });
    // A reload empties the page's memory: the plan is gone.
    clearPlansInMemory();
    expect(findPlan(id)).toBeUndefined();
  });

  it("keeps the plan in memory when storage cannot even be read", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new DOMException("denied", "SecurityError");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("denied", "SecurityError");
    });
    const { id, persisted } = savePlan(RUN);
    expect(persisted).toBe(false);
    expect(findPlan(id)?.persisted).toBe(false);
  });

  it("ignores unreadable stored data and starts over", () => {
    localStorage.setItem(STORAGE_KEY, "{not json");
    expect(findPlan("x")).toBeUndefined();
    const { id } = savePlan(RUN);
    expect(storedIds()).toEqual([id]);
    localStorage.setItem(STORAGE_KEY, JSON.stringify([{ id: "bad" }, { id }]));
    expect(findPlan("bad")).toBeUndefined();
  });

  describe("entries it cannot show", () => {
    function entry(
      id: string,
      overrides: Record<string, unknown> = {},
      result: unknown = SAMPLE_PLAN,
    ) {
      return {
        id,
        schema_version: STORED_PLAN_VERSION,
        plan: { goal_event_id: "ironman_70_3", result, created_at: "2026-12-04T10:00:00.000Z" },
        ...overrides,
      };
    }

    function store(entries: unknown[]): void {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(entries));
    }

    it("stores each entry with the current schema version", () => {
      const { id } = savePlan(RUN);
      expect(JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "[]")).toEqual([
        expect.objectContaining({ id, schema_version: STORED_PLAN_VERSION }),
      ]);
    });

    it.each([
      ["another schema version", entry("bad", { schema_version: STORED_PLAN_VERSION + 1 })],
      ["no schema version", entry("bad", { schema_version: undefined })],
    ])("an entry with %s is absent and removed; the others stay", (_name, bad) => {
      store([bad, entry("good")]);
      expect(findPlan("bad")).toBeUndefined();
      expect(storedIds()).toEqual(["good"]);
      expect(findPlan("good")?.plan.result).toEqual(SAMPLE_PLAN);
    });

    const noField: Partial<PlanResult> = { ...SAMPLE_PLAN };
    delete noField.field;
    it.each([
      ["no result", null],
      ["days missing", { ...SAMPLE_PLAN, days: undefined }],
      ["weekly_summary not an array", { ...SAMPLE_PLAN, weekly_summary: {} }],
      ["predicted_splits an array", { ...SAMPLE_PLAN, predicted_splits: [] }],
      ["model_provenance missing", { ...SAMPLE_PLAN, model_provenance: undefined }],
      ["field missing", noField],
      ["field not an object", { ...SAMPLE_PLAN, field: "synthetic" }],
    ])("a result with %s is absent and removed", (_name, result) => {
      store([entry("bad", {}, result), entry("good")]);
      expect(findPlan("bad")).toBeUndefined();
      expect(storedIds()).toEqual(["good"]);
    });

    it("a result whose field is null is shown", () => {
      store([entry("old-field", {}, { ...SAMPLE_PLAN, field: null })]);
      expect(findPlan("old-field")?.persisted).toBe(true);
    });

    it("unparseable storage is cleared on the next read", () => {
      localStorage.setItem(STORAGE_KEY, "{not json");
      expect(findPlan("x")).toBeUndefined();
      expect(localStorage.getItem(STORAGE_KEY)).toBe("[]");
    });
  });
});

/** `value` as JSON with every object's keys sorted, so the text does not depend on key order. */
function canonicalJson(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(canonicalJson).join(",")}]`;
  if (typeof value === "object" && value !== null) {
    const entries = Object.entries(value).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
    return `{${entries.map(([k, v]) => `${JSON.stringify(k)}:${canonicalJson(v)}`).join(",")}}`;
  }
  return JSON.stringify(value);
}

/** `PlanResultOut` and every schema it refers to, directly or not, by name. */
function planResultSchemas(): Record<string, unknown> {
  const all: Record<string, unknown> = openapi.components.schemas;
  const found: Record<string, unknown> = {};
  const visit = (name: string) => {
    if (name in found) return;
    const schema = all[name];
    if (schema === undefined) throw new Error(`openapi.json has no schema ${name}`);
    found[name] = schema;
    for (const [, ref] of JSON.stringify(schema).matchAll(/"#\/components\/schemas\/([^"]+)"/g)) {
      if (ref !== undefined) visit(ref);
    }
  };
  visit("PlanResultOut");
  return found;
}

describe("stored plans and the API's plan schema", () => {
  it("STORED_PLAN_VERSION was bumped when PlanResultOut's schema changed", async () => {
    // A plan stored by an older deploy is shown by the newer one only while the schema is the
    // same. If this fails after `npm run api:snapshot`, bump STORED_PLAN_VERSION and set
    // STORED_PLAN_SCHEMA_SHA256 to the hash received here (both in planStore.ts).
    const text = canonicalJson(planResultSchemas());
    const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
    const bytes = Array.from(new Uint8Array(digest));
    const hash = bytes.map((b) => b.toString(16).padStart(2, "0")).join("");
    expect(hash).toBe(STORED_PLAN_SCHEMA_SHA256);
  });
});
