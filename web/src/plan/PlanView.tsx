import { useEffect, useMemo, useRef, useState } from "react";
import type { ExportKind } from "../api/client";
import type { PlanResult } from "../api/types";
import { planFieldSentence } from "../lib/field";
import { useMediaQuery } from "../lib/useMediaQuery";
import { ExportButtons } from "./ExportButtons";
import { ModelAssumptions } from "./ModelAssumptions";
import { PlanCalendar } from "./PlanCalendar";
import { PlanHeader } from "./PlanHeader";
import { PlanList } from "./PlanList";
import { Splits } from "./Splits";
import { ViewToggle, type PlanViewMode } from "./ViewToggle";
import { buildWeeks } from "./weeks";

export function PlanView({
  planId,
  result,
  raceName = null,
  eventType = null,
  download,
  notice = null,
}: {
  /** The plan's id: a job id, or the id a stored plan is kept under. */
  planId: string;
  result: PlanResult;
  /** The display name of the race the plan was made for, once known. */
  raceName?: string | null;
  /** The event type of that race, once known. */
  eventType?: string | null;
  /** Downloads one of the plan's exports. */
  download: (kind: ExportKind) => Promise<void>;
  /** One line under the header, such as that the plan will not survive a reload. */
  notice?: string | null;
}) {
  // The field recorded with the plan, not today's field of its race.
  const field = planFieldSentence(result.field);
  const headingRef = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    headingRef.current?.focus();
  }, []);
  const wide = useMediaQuery("(min-width: 768px)");
  const [chosen, setChosen] = useState<PlanViewMode | null>(null);
  const mode: PlanViewMode = chosen ?? (wide ? "grid" : "list");
  const weeks = useMemo(
    () => buildWeeks(result.days, result.weekly_summary),
    [result.days, result.weekly_summary],
  );

  return (
    <section
      data-plan-id={planId}
      data-qualified={result.qualified}
      className="space-y-6"
    >
      <h1 ref={headingRef} tabIndex={-1} className="text-xl font-semibold">
        Your plan
      </h1>
      <PlanHeader result={result} raceName={raceName} eventType={eventType} field={field} />
      {notice !== null ? <p className="text-sm font-medium">{notice}</p> : null}
      <Splits splits={result.predicted_splits} />
      <ExportButtons download={download} />
      <ViewToggle mode={mode} onChange={setChosen} />
      {mode === "grid" ? <PlanCalendar weeks={weeks} /> : <PlanList weeks={weeks} />}
      <ModelAssumptions rows={result.model_provenance} field={field} />
    </section>
  );
}
