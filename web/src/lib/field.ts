import type { EventSummary } from "../api/types";

type Field = Pick<
  EventSummary,
  "field_source" | "field_synthetic" | "field_races" | "field_years"
>;

/**
 * One sentence on the results a race is compared against, or null when its type
 * has no field (`field_races` 0): no sentence rather than a wrong one.
 */
export function fieldSentence(field: Field): string | null {
  if (field.field_races <= 0) return null;
  if (field.field_synthetic) {
    return "Compared against a synthetic field of finishers, not real race results.";
  }
  const races = `${String(field.field_races)} ${field.field_races === 1 ? "race" : "races"}`;
  const years = field.field_years ? ` (${field.field_years.split(",").join(", ")})` : "";
  const source = field.field_source.replace(/\.+$/, "");
  return `Compared against results from ${races}${years}.${source ? ` Source: ${source}.` : ""}`;
}
