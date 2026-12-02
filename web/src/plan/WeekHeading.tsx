import { formatShortDate } from "../lib/dates";
import { formatHours } from "../lib/format";
import type { Week } from "./weeks";

export function WeekHeading({ week }: { week: Week }) {
  const { summary } = week;
  return (
    <span className="flex flex-wrap items-baseline gap-x-3 text-sm font-semibold">
      <span>{`Week ${String(week.index)} · ${formatShortDate(week.monday)}`}</span>
      {summary ? (
        <span className="font-normal text-gray-700">
          {`uses ${formatHours(summary.minutes_used)} of ${formatHours(summary.ceiling_minutes)} h`}
        </span>
      ) : null}
    </span>
  );
}
