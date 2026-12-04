import { afterEach, describe, expect, it, vi } from "vitest";
import type { PlanRun } from "../api/types";
import { SAMPLE_PLAN } from "../test/samplePlans";
import {
  clearPlansInMemory,
  findPlan,
  MAX_STORED_PLANS,
  savePlan,
  STORAGE_KEY,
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
});
