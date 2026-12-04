import { Outlet, useParams } from "react-router";
import { ApiError, downloadExport, type ExportKind } from "../api/client";
import { usePlanJob } from "../api/queries";
import { PlanNotFound } from "../plan/PlanNotFound";
import type { PlanOutletContext } from "../plan/planOutlet";
import { PlanView } from "../plan/PlanView";
import { useRace } from "../plan/useRace";
import { ErrorAlert } from "../ui/ErrorAlert";
import { FailedScreen } from "./FailedScreen";
import { GeneratingScreen } from "./GeneratingScreen";

/** `/plans/:jobId` in jobs mode: polls the job, then shows its plan. */
export function PlanJobRoute() {
  const { jobId = "" } = useParams();
  const { data, error } = usePlanJob(jobId);
  const race = useRace(data?.goal_event_id);

  if (data === undefined) {
    if (error instanceof ApiError && error.status === 404) {
      return <PlanNotFound message={error.message} />;
    }
    if (error) return <ErrorAlert error={error} />;
    return <p>Loading plan…</p>;
  }

  const alert = error ? <ErrorAlert error={error} /> : null;

  if (data.status === "failed") {
    return (
      <>
        {alert}
        <FailedScreen key={jobId} error={data.error} />
      </>
    );
  }
  if (data.status === "done" && data.result) {
    const context: PlanOutletContext = { planId: jobId, result: data.result };
    return (
      <>
        {alert}
        <PlanView
          planId={jobId}
          result={data.result}
          raceName={race.name}
          eventType={race.eventType}
          download={(kind: ExportKind) => downloadExport(jobId, kind)}
        />
        <Outlet context={context} />
      </>
    );
  }
  return (
    <>
      {alert}
      <GeneratingScreen key={jobId} status={data.status} progress={data.progress} />
    </>
  );
}
