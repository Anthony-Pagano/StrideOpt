import { useEffect, useMemo, useRef, useState } from "react";
import type { PlanResult } from "../api/types";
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
  jobId,
  result,
  field = null,
}: {
  jobId: string;
  result: PlanResult;
  /** The sentence on the field the plan's race is compared against, if known. */
  field?: string | null;
}) {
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
      data-job-id={jobId}
      data-qualified={result.qualified}
      className="space-y-6"
    >
      <h1 ref={headingRef} tabIndex={-1} className="text-xl font-semibold">
        Your plan
      </h1>
      <PlanHeader result={result} />
      <Splits splits={result.predicted_splits} />
      <ExportButtons jobId={jobId} />
      <ViewToggle mode={mode} onChange={setChosen} />
      {mode === "grid" ? <PlanCalendar weeks={weeks} /> : <PlanList weeks={weeks} />}
      <ModelAssumptions rows={result.model_provenance} field={field} />
    </section>
  );
}
