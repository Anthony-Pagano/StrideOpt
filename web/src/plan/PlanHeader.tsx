import type { PlanResult } from "../api/types";
import { headline } from "./outcome";

/**
 * The headline, then the race and the field the plan was computed against: always
 * visible, never inside a collapsed section. `raceName` is null until it is known.
 */
export function PlanHeader({
  result,
  raceName,
  field,
}: {
  result: PlanResult;
  raceName: string | null;
  field: string;
}) {
  const { text } = headline(result);
  return (
    <header className="space-y-1">
      <h2 className="text-lg font-semibold">{text}</h2>
      {raceName !== null ? <p className="text-sm">Race: {raceName}</p> : null}
      <p className="text-sm text-gray-700">{field}</p>
      <p className="text-sm text-gray-700">Predictions are approximate, to within a few minutes.</p>
      {result.search_meta.mode === "mock" ? (
        <p className="text-sm text-gray-700">
          Sample plan from the mock API — not engine output.
        </p>
      ) : null}
    </header>
  );
}
