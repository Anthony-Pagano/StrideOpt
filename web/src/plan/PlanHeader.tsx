import type { PlanResult } from "../api/types";
import { headline } from "./outcome";

export function PlanHeader({ result }: { result: PlanResult }) {
  const { text } = headline(result);
  return (
    <header className="space-y-1">
      <h2 className="text-lg font-semibold">{text}</h2>
      <p className="text-sm text-gray-700">Predictions are approximate, to within a few minutes.</p>
      {result.search_meta.mode === "mock" ? (
        <p className="text-sm text-gray-700">
          Sample plan from the mock API — not engine output.
        </p>
      ) : null}
    </header>
  );
}
