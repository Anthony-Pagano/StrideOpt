import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import type { JobStatus } from "../api/types";

export function GeneratingScreen({
  status,
  progress,
}: {
  status: JobStatus["status"];
  progress: number;
}) {
  const headingRef = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    headingRef.current?.focus();
  }, []);

  // Once progress drops below the maximum seen, the search is being refined;
  // that label sticks (state, adjusted during render) until this screen unmounts.
  const [maxSeen, setMaxSeen] = useState(progress);
  const [refining, setRefining] = useState(false);
  if (progress > maxSeen) setMaxSeen(progress);
  else if (progress < maxSeen && !refining) setRefining(true);

  const percent = Math.round(progress * 100);
  let label = "Generating your plan…";
  if (status === "queued") label = "Waiting to start…";
  else if (refining) label = "Refining the search…";

  return (
    <section className="space-y-4">
      <h1 ref={headingRef} tabIndex={-1} className="text-xl font-semibold">
        Building your plan
      </h1>
      <p aria-live="polite">{label}</p>
      <div className="flex items-center gap-3">
        <div
          role="progressbar"
          aria-label="Plan generation progress"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={percent}
          className="h-3 flex-1 overflow-hidden rounded bg-gray-200"
        >
          <div className="h-full bg-blue-700" style={{ width: String(percent) + "%" }} />
        </div>
        <span>{String(percent) + "%"}</span>
      </div>
      <Link to="/setup/review" className="text-blue-800 underline">
        Cancel
      </Link>
    </section>
  );
}
