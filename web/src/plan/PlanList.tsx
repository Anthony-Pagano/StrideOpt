import { Link } from "react-router";
import { formatDay } from "../lib/dates";
import { formatMinutes } from "../lib/format";
import { SportBadge } from "../ui/SportBadge";
import { WeekHeading } from "./WeekHeading";
import type { Cell, Week } from "./weeks";

function Line({ cell }: { cell: Cell }) {
  if (cell.kind === "empty") return null;
  if (cell.kind === "race") {
    return (
      <li className="flex gap-3 py-1 text-sm font-semibold">
        <span className="w-24 shrink-0">{formatDay(cell.date)}</span>
        <span>Race day</span>
      </li>
    );
  }
  const { day } = cell;
  if (day.sport === "rest") {
    return (
      <li className="flex gap-3 py-1 text-sm text-gray-600">
        <span className="w-24 shrink-0">{formatDay(day.date)}</span>
        <span>Rest</span>
      </li>
    );
  }
  return (
    <li>
      <Link
        to={`days/${day.date}`}
        className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded py-1 text-sm text-gray-900 hover:bg-gray-100"
      >
        <span className="w-24 shrink-0">{formatDay(day.date)}</span>
        <SportBadge sport={day.sport} />
        <span>{day.name}</span>
        <span className="text-gray-700">{formatMinutes(day.duration_min)}</span>
      </Link>
    </li>
  );
}

export function PlanList({ weeks }: { weeks: Week[] }) {
  return (
    <div className="space-y-6">
      {weeks.map((week) => (
        <section key={week.monday} className="space-y-1">
          <h3>
            <WeekHeading week={week} />
          </h3>
          <ul className="divide-y divide-gray-100">
            {week.cells.map((cell, i) => (
              <Line key={String(i)} cell={cell} />
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
