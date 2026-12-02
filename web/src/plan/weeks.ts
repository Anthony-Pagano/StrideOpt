import type { Day, WeekSummary } from "../api/types";
import { addDays, daysBetween, mondayOf } from "../lib/dates";

export type Cell =
  | { kind: "empty"; date: string }
  | { kind: "day"; day: Day }
  | { kind: "race"; date: string };

export type Week = {
  index: number;
  monday: string;
  cells: Cell[];
  summary: WeekSummary | null;
};

export function buildWeeks(days: Day[], summaries: WeekSummary[]): Week[] {
  const first = days[0];
  const last = days[days.length - 1];
  if (!first || !last) return [];
  const raceDate = addDays(last.date, 1);
  const byDate = new Map(days.map((d) => [d.date, d]));
  const bySummary = new Map(summaries.map((s) => [mondayOf(s.week_start), s]));
  const firstMonday = mondayOf(first.date);
  const count = daysBetween(firstMonday, mondayOf(raceDate)) / 7 + 1;

  return Array.from({ length: count }, (_, i) => {
    const monday = addDays(firstMonday, i * 7);
    const cells: Cell[] = Array.from({ length: 7 }, (_, j): Cell => {
      const date = addDays(monday, j);
      const day = byDate.get(date);
      if (day) return { kind: "day", day };
      if (date === raceDate) return { kind: "race", date };
      return { kind: "empty", date };
    });
    return { index: i + 1, monday, cells, summary: bySummary.get(monday) ?? null };
  });
}
