import { Link } from "react-router";
import { formatDay } from "../lib/dates";
import { formatMinutes } from "../lib/format";
import { SportBadge } from "../ui/SportBadge";
import type { Cell } from "./weeks";

export function DayCell({ cell }: { cell: Cell }) {
  if (cell.kind === "empty") return null;
  if (cell.kind === "race") {
    return <p className="text-sm font-semibold">Race day</p>;
  }
  const { day } = cell;
  if (day.sport === "rest") {
    return <p className="text-sm text-gray-600">Rest</p>;
  }
  return (
    <Link
      to={`days/${day.date}`}
      className="block space-y-1 rounded p-1 text-sm text-gray-900 hover:bg-gray-100 focus-visible:outline-2"
    >
      <span className="sr-only">{formatDay(day.date)}</span>
      <SportBadge sport={day.sport} />
      <span className="block">{day.name}</span>
      <span className="block text-gray-700">{formatMinutes(day.duration_min)}</span>
    </Link>
  );
}
