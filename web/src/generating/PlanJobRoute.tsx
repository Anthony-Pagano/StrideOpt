import { useEffect, useRef } from "react";
import { Link, Outlet, useParams } from "react-router";
import { ApiError } from "../api/client";
import { useAllEvents, usePlanJob } from "../api/queries";
import { fieldSentence } from "../lib/field";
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

const FIELD_NOT_LOADED = "The field behind this race could not be loaded.";

/**
 * The field sentence for the race a plan was requested for, looked up among every event
 * (a plan may be for a specific race). Null while loading, or if the race is not listed.
 */
function usePlanField(eventId: string | undefined): string | null {
  const events = useAllEvents();
  if (eventId === undefined) return null;
  if (events.data === undefined) return events.isError ? FIELD_NOT_LOADED : null;
  const race = events.data.find((e) => e.id === eventId);
  return race ? fieldSentence(race) : null;
}

export function PlanJobRoute() {
  const { jobId = "" } = useParams();
  const { data, error } = usePlanJob(jobId);
  const field = usePlanField(data?.goal_event_id);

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
        <PlanView jobId={jobId} result={data.result} field={field} />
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
