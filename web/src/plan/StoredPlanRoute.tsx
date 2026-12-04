import { useMemo } from "react";
import { Outlet, useParams } from "react-router";
import { downloadPlanExport, type ExportKind } from "../api/client";
import { PlanNotFound } from "./PlanNotFound";
import type { PlanOutletContext } from "./planOutlet";
import { findPlan } from "./planStore";
import { PlanView } from "./PlanView";
import { useRace } from "./useRace";

export const STORED_PLAN_NOT_FOUND =
  "Plans are kept only in the browser that made them. Start over to make a new one.";
export const NOT_SAVED_NOTICE =
  "This browser could not save the plan, so it will not survive a reload. Download it to keep a copy.";

/** `/plans/:planId` in sync mode: a plan this browser keeps, read once (no polling). */
export function StoredPlanRoute() {
  const { planId = "" } = useParams();
  const found = useMemo(() => findPlan(planId), [planId]);
  const race = useRace(found?.plan.goal_event_id);

  if (!found) return <PlanNotFound message={STORED_PLAN_NOT_FOUND} />;
  const { result } = found.plan;
  const context: PlanOutletContext = { planId, result };
  return (
    <>
      <PlanView
        planId={planId}
        result={result}
        raceName={race.name}
        eventType={race.eventType}
        download={(kind: ExportKind) => downloadPlanExport(planId, result, kind)}
        notice={found.persisted ? null : NOT_SAVED_NOTICE}
      />
      <Outlet context={context} />
    </>
  );
}
