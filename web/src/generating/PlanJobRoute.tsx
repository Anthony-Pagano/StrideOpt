import { useEffect, useRef } from "react";
import { Link, Outlet, useParams } from "react-router";
import { ApiError } from "../api/client";
import { useAllEvents, usePlanJob } from "../api/queries";
import { PlanView } from "../plan/PlanView";
import { ErrorAlert } from "../ui/ErrorAlert";
import { FailedScreen } from "./FailedScreen";
import { GeneratingScreen } from "./GeneratingScreen";

function NotFoundScreen({ message }: { message: string }) {
  const headingRef = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    headingRef.current?.focus();
  }, []);
  return (
    <section className="space-y-4">
      <h1 ref={headingRef} tabIndex={-1} className="text-xl font-semibold">
        Plan not found
      </h1>
      <p role="alert">{message}</p>
      <Link to="/setup/goal" className="text-blue-800 underline">
        Start over
      </Link>
    </section>
  );
}

/**
 * The race a plan was requested for, looked up among every event (a plan may be for a
 * specific race): its display name, or its id when the list failed or no longer has it, and
 * its event type, or null then; both null while loading. The field itself comes from the
 * plan's result, not from this list.
 */
function useRace(eventId: string | undefined): { name: string | null; eventType: string | null } {
  const events = useAllEvents();
  if (eventId === undefined) return { name: null, eventType: null };
  if (events.data === undefined) return { name: events.isError ? eventId : null, eventType: null };
  const event = events.data.find((e) => e.id === eventId);
  return { name: event?.name ?? eventId, eventType: event?.event_type ?? null };
}

export function PlanJobRoute() {
  const { jobId = "" } = useParams();
  const { data, error } = usePlanJob(jobId);
  const race = useRace(data?.goal_event_id);

  if (data === undefined) {
    if (error instanceof ApiError && error.status === 404) {
      return <NotFoundScreen message={error.message} />;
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
    return (
      <>
        {alert}
        <PlanView
          jobId={jobId}
          result={data.result}
          raceName={race.name}
          eventType={race.eventType}
        />
        <Outlet />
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
