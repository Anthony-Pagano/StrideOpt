import type { PlanResult, PlanRun } from "../api/types";

/** A plan made in sync mode, as this browser keeps it. */
export interface StoredPlan {
  goal_event_id: string;
  result: PlanResult;
  /** When the browser received the plan (ISO 8601). */
  created_at: string;
}

/** A plan found by its id, and whether it is in `localStorage` (false: in page memory only). */
export interface FoundPlan {
  plan: StoredPlan;
  persisted: boolean;
}

export const STORAGE_KEY = "strideopt.plans";
export const MAX_STORED_PLANS = 10;
/**
 * The shape of a stored entry and its plan. Bump it whenever either changes: an entry with
 * another version (made by an older or newer deploy) is treated as absent and removed.
 */
export const STORED_PLAN_VERSION = 1;
/**
 * The SHA-256 of `PlanResultOut`'s schema (with the schemas it refers to) in `web/openapi.json`
 * when STORED_PLAN_VERSION was last set. Bump both together: a test fails when the schema
 * changes and this hash does not (planStore.test.ts).
 */
export const STORED_PLAN_SCHEMA_SHA256 =
  "7f57e784ea2b1ac9f0f32c377343bb96c78611d9072f22adaeebb5d5d87163a4";

interface Entry {
  id: string;
  schema_version: number;
  plan: StoredPlan;
}

// Plans that could not be written to localStorage, kept for the life of the page.
const inMemory = new Map<string, StoredPlan>();

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** Enough of a `PlanResultOut` for the plan view to render it: the parts it reads. */
function isPlanResult(value: unknown): value is PlanResult {
  if (!isRecord(value)) return false;
  return (
    Array.isArray(value.days) &&
    Array.isArray(value.weekly_summary) &&
    isRecord(value.predicted_splits) &&
    Array.isArray(value.model_provenance) &&
    (value.field === null || isRecord(value.field))
  );
}

function isEntry(value: unknown): value is Entry {
  if (!isRecord(value)) return false;
  const { id, schema_version, plan } = value;
  if (typeof id !== "string" || schema_version !== STORED_PLAN_VERSION || !isRecord(plan)) {
    return false;
  }
  return (
    typeof plan.goal_event_id === "string" &&
    typeof plan.created_at === "string" &&
    isPlanResult(plan.result)
  );
}

/**
 * The stored plans that can be shown, newest first (empty when storage is unavailable or
 * unreadable), and whether storage also held entries that cannot.
 */
function readEntries(): { entries: Entry[]; unusable: boolean } {
  let raw: string | null;
  try {
    raw = window.localStorage.getItem(STORAGE_KEY);
  } catch {
    return { entries: [], unusable: false };
  }
  if (raw === null) return { entries: [], unusable: false };
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return { entries: [], unusable: true };
  }
  if (!Array.isArray(parsed)) return { entries: [], unusable: true };
  const entries = parsed.filter(isEntry);
  return { entries, unusable: entries.length < parsed.length };
}

/** Rewrites storage with only `entries`, dropping what cannot be shown; best effort. */
function prune(entries: Entry[]): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(entries));
  } catch {
    // Storage unavailable: the unusable entries are skipped on every read anyway.
  }
}

/**
 * Writes `entry` first, then as many of the `older` plans as fit, up to MAX_STORED_PLANS in all:
 * when storage is full, the oldest plans are dropped first. False when even `entry` alone cannot
 * be written (storage unavailable or full).
 */
function writeEntries(entry: Entry, older: Entry[]): boolean {
  for (let keep = Math.min(older.length, MAX_STORED_PLANS - 1); keep >= 0; keep--) {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify([entry, ...older.slice(0, keep)]));
      return true;
    } catch {
      // Unavailable or full: try again with one plan fewer.
    }
  }
  return false;
}

/**
 * Keeps a plan just made under a new id: in `localStorage` with the most recent plans, or, when
 * that fails, in this page's memory (`persisted` false), where a reload loses it.
 */
export function savePlan(run: PlanRun, now: Date = new Date()): { id: string; persisted: boolean } {
  const id = crypto.randomUUID();
  const plan: StoredPlan = {
    goal_event_id: run.goal_event_id,
    result: run.result,
    created_at: now.toISOString(),
  };
  const entry: Entry = { id, schema_version: STORED_PLAN_VERSION, plan };
  if (writeEntries(entry, readEntries().entries)) return { id, persisted: true };
  inMemory.set(id, plan);
  return { id, persisted: false };
}

/**
 * The plan kept under `id`, or undefined when this browser has none or only one it cannot show
 * (another schema version, or malformed), which is then removed.
 */
export function findPlan(id: string): FoundPlan | undefined {
  const memory = inMemory.get(id);
  if (memory) return { plan: memory, persisted: false };
  const { entries, unusable } = readEntries();
  if (unusable) prune(entries);
  const entry = entries.find((e) => e.id === id);
  return entry ? { plan: entry.plan, persisted: true } : undefined;
}

/** Forgets the plans kept in memory (for tests). */
export function clearPlansInMemory(): void {
  inMemory.clear();
}
