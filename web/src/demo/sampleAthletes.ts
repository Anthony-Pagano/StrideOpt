import type { Profile } from "../api/types";
import { formatSegmentDuration } from "../lib/format";
import athletesJson from "./athletes.json";

/**
 * The sample athletes whose plans the demo shows, as request bodies keyed by generic race id,
 * which is also the race's event type. `scripts/make_demo_plans.py` (repository root) writes
 * athletes.json together with the plans in plans/; contract.test.ts validates every entry
 * against ProfileRequest, which proves this cast.
 */
export const SAMPLE_ATHLETES = athletesJson as Readonly<Record<string, Profile>>;

/** The sample athlete of an event type's demo plan, or null if there is none (or no type yet). */
export function sampleAthleteFor(eventType: string | null | undefined): Profile | null {
  if (eventType === null || eventType === undefined) return null;
  return SAMPLE_ATHLETES[eventType] ?? null;
}

function benchmarks(b: Profile["benchmarks"]): string[] {
  const parts: string[] = [];
  if (b.bike?.ftp_watts != null) parts.push(`bike FTP ${String(b.bike.ftp_watts)} W`);
  if (b.bike?.twenty_min_power_watts != null) {
    parts.push(`bike 20-minute power ${String(b.bike.twenty_min_power_watts)} W`);
  }
  if (b.run?.five_k_seconds != null) {
    parts.push(`5 km run in ${formatSegmentDuration(b.run.five_k_seconds)}`);
  }
  if (b.run?.ten_k_seconds != null) {
    parts.push(`10 km run in ${formatSegmentDuration(b.run.ten_k_seconds)}`);
  }
  if (b.swim) {
    parts.push(
      `400 m swim in ${formatSegmentDuration(b.swim.css_400_seconds)}`,
      `200 m swim in ${formatSegmentDuration(b.swim.css_200_seconds)}`,
    );
  }
  return parts;
}

/** "Sample athlete: goal 5:30:00; bike FTP 250 W, 10 km run in 45:00, …." */
export function sampleAthleteLine(athlete: Profile): string {
  const goal = formatSegmentDuration(athlete.goal_time_seconds);
  return `Sample athlete: goal ${goal}; ${benchmarks(athlete.benchmarks).join(", ")}.`;
}
