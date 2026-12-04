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

interface Entry {
  id: string;
  plan: StoredPlan;
}

// Plans that could not be written to localStorage, kept for the life of the page.
const inMemory = new Map<string, StoredPlan>();

function isEntry(value: unknown): value is Entry {
  if (typeof value !== "object" || value === null) return false;
  const { id, plan } = value as Record<string, unknown>;
  if (typeof id !== "string" || typeof plan !== "object" || plan === null) return false;
  const { goal_event_id, result, created_at } = plan as Record<string, unknown>;
  return (
    typeof goal_event_id === "string" &&
    typeof created_at === "string" &&
    typeof result === "object" &&
    result !== null
  );
}

/** The stored plans, newest first; empty when storage is unavailable or unreadable. */
function readEntries(): Entry[] {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (raw === null) return [];
    const parsed: unknown = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.filter(isEntry) : [];
  } catch {
    return [];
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
  if (writeEntries({ id, plan }, readEntries())) return { id, persisted: true };
  inMemory.set(id, plan);
  return { id, persisted: false };
}

/** The plan kept under `id`, or undefined when this browser has none. */
export function findPlan(id: string): FoundPlan | undefined {
  const memory = inMemory.get(id);
  if (memory) return { plan: memory, persisted: false };
  const entry = readEntries().find((e) => e.id === id);
  return entry ? { plan: entry.plan, persisted: true } : undefined;
}

/** Forgets the plans kept in memory (for tests). */
export function clearPlansInMemory(): void {
  inMemory.clear();
}
