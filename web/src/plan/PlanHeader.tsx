import type { PlanResult } from "../api/types";
import { sampleAthleteFor, sampleAthleteLine } from "../demo/sampleAthletes";
import { headline } from "./outcome";

/**
 * The headline, then the race and the field the plan was computed against: always
 * visible, never inside a collapsed section. `raceName` and `eventType` are null until
 * they are known. In mock mode, right under the headline (whose goal is the sample
 * athlete's), it says the plan is a sample athlete's, precomputed, and names that athlete's
 * goal and benchmarks once the race's event type is known.
 */
export function PlanHeader({
  result,
  raceName,
  eventType,
  field,
}: {
  result: PlanResult;
  raceName: string | null;
  eventType: string | null;
  field: string;
}) {
  const { text } = headline(result);
  // Read inline, not through a helper: a build replaces it with a constant, so a build without
  // the mock (the live site) drops the demo lines and the sample athletes.
  const mock = import.meta.env.VITE_USE_MOCK === "true";
  const athlete = mock ? sampleAthleteFor(eventType) : null;
  return (
    <header className="space-y-1">
      <h2 className="text-lg font-semibold">{text}</h2>
      {mock ? (
        <p className="text-sm">
          Demo: the optimiser's plan for a sample athlete at this distance, computed in advance.
          Of your answers, only the race's distance is used.
        </p>
      ) : null}
      {athlete ? <p className="text-sm">{sampleAthleteLine(athlete)}</p> : null}
      {raceName !== null ? <p className="text-sm">Race: {raceName}</p> : null}
      <p className="text-sm text-gray-700">{field}</p>
      <p className="text-sm text-gray-700">Predictions are approximate, to within a few minutes.</p>
    </header>
  );
}
