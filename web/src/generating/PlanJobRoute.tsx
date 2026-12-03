import { useEffect, useRef } from "react";
import { Link, Outlet, useParams } from "react-router";
import { ApiError } from "../api/client";
import { useEvents, usePlanEventId, usePlanJob } from "../api/queries";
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

/** The field sentence for the race a plan was made for; null if that race is unknown or not listed. */
function usePlanField(jobId: string): string | null {
  const eventId = usePlanEventId(jobId);
  const events = useEvents();
  const race = events.data?.find((e) => e.id === eventId);
  return race ? fieldSentence(race) : null;
}

export function PlanJobRoute() {
  const { jobId = "" } = useParams();
  const { data, error } = usePlanJob(jobId);
  const field = usePlanField(jobId);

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
