import { addDays } from "../lib/dates";
import { DayCell } from "./DayCell";
import { WeekHeading } from "./WeekHeading";
import type { Week } from "./weeks";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function dayNumber(date: string): string {
  return String(Number(date.slice(8)));
}

export function PlanCalendar({ weeks }: { weeks: Week[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[56rem] table-fixed border-collapse">
        <thead>
          <tr>
            {WEEKDAYS.map((d) => (
              <th key={d} scope="col" className="p-1 text-left text-xs text-gray-700">
                {d}
              </th>
            ))}
          </tr>
        </thead>
        {weeks.map((week) => (
          <tbody key={week.monday} className="border-t border-gray-300">
            <tr>
              <th colSpan={7} scope="rowgroup" className="p-1 text-left">
                <WeekHeading week={week} />
              </th>
            </tr>
            <tr>
              {week.cells.map((cell, i) => (
                <td
                  key={addDays(week.monday, i)}
                  className="h-24 border border-gray-200 p-1 align-top"
                >
                  {cell.kind === "empty" ? null : (
                    <>
                      <p className="text-xs text-gray-600">
                        {dayNumber(addDays(week.monday, i))}
                      </p>
                      <DayCell cell={cell} />
                    </>
                  )}
                </td>
              ))}
            </tr>
          </tbody>
        ))}
      </table>
    </div>
  );
}
