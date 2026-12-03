import type { EventSummary } from "../api/types";

type Field = Pick<
  EventSummary,
  "field_source" | "field_synthetic" | "field_races" | "field_years"
>;

/**
 * Stored years ("2015,2016,2017,2019") as ranges and single years ("2015–2017, 2019").
 * A value that is not a list of years is shown as stored.
 */
export function formatYears(stored: string): string {
  const parts = stored
    .split(",")
    .map((p) => p.trim())
    .filter((p) => p !== "");
  if (!parts.every((p) => /^\d+$/.test(p))) return stored;
  const years = [...new Set(parts.map(Number))].sort((a, b) => a - b);
  const ranges: string[] = [];
  let i = 0;
  while (i < years.length) {
    let j = i;
    while (j + 1 < years.length && years[j + 1] === (years[j] ?? 0) + 1) j += 1;
    const first = String(years[i]);
    ranges.push(j > i ? `${first}–${String(years[j])}` : first);
    i = j + 1;
  }
  return ranges.join(", ");
}

function sentence(source: string, synthetic: boolean, races: number, years: string): string {
  if (synthetic) {
    return "Compared against a synthetic field of finishers, not real race results.";
  }
  const count = races > 0 ? ` from ${String(races)} ${races === 1 ? "race" : "races"}` : "";
  const shown = formatYears(years);
  const when = shown ? ` (${shown})` : "";
  const named = source.replace(/\.+$/, "");
  return `Compared against results${count}${when}.${named ? ` Source: ${named}.` : ""}`;
}

/**
 * One sentence on the results a race is compared against, or null when its type
 * has no field (`field_races` 0): no sentence rather than a wrong one.
 */
export function fieldSentence(field: Field): string | null {
  if (field.field_races <= 0) return null;
  return sentence(field.field_source, field.field_synthetic, field.field_races, field.field_years);
}
