import { useEffect, useRef, useState } from "react";

/** How long the planning screen waits before saying long blocks take longer. */
export const STILL_PLANNING_AFTER_MS = 90_000;

/**
 * The generating screen while one `POST /api/plans/run` is in flight (sync mode): the request
 * reports no progress, so neither does this screen.
 */
export function PlanningScreen({ onCancel }: { onCancel: () => void }) {
  const headingRef = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    headingRef.current?.focus();
  }, []);
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => {
      setSlow(true);
    }, STILL_PLANNING_AFTER_MS);
    return () => {
      clearTimeout(timer);
    };
  }, []);

  return (
    <section className="space-y-4">
      <h1 ref={headingRef} tabIndex={-1} className="text-xl font-semibold">
        Building your plan
      </h1>
      <div className="flex items-center gap-3">
        <span
          aria-hidden="true"
          className="inline-block h-5 w-5 shrink-0 rounded-full border-2 border-blue-700 border-t-transparent motion-safe:animate-spin"
        />
        <div aria-live="polite">
          <p>Planning your block… this can take up to a minute.</p>
          {slow ? <p>Still planning — long blocks take longer.</p> : null}
        </div>
      </div>
      <button type="button" onClick={onCancel} className="text-blue-800 underline">
        Cancel
      </button>
    </section>
  );
}
