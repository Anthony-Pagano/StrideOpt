import type { Sport } from "../api/types";
import { SPORTS } from "./sports";

/** Icon plus text label; the sport colour is on the icon and a border, never on the text. */
export function SportBadge({ sport }: { sport: Sport }) {
  const { label, color, icon } = SPORTS[sport];
  return (
    <span
      className="inline-flex items-center gap-1 rounded border-l-4 bg-white px-1.5 py-0.5 text-xs font-medium text-gray-900"
      style={{ borderLeftColor: color ?? "#6b7280" }}
    >
      {icon({ color })}
      {label}
    </span>
  );
}
