import { useCallback, useEffect, useId, useRef } from "react";
import { useNavigate, useParams } from "react-router";
import { usePlanJob } from "../api/queries";
import type { Segment } from "../api/types";
import { formatDay, isIsoDate } from "../lib/dates";
import { formatMinutes, formatSegmentDuration } from "../lib/format";
import { SportBadge } from "../ui/SportBadge";

function segmentSize(s: Segment): string {
  if (s.duration_s !== null) return formatSegmentDuration(s.duration_s);
  if (s.distance_m !== null) return `${String(s.distance_m)} m`;
  return "";
}

export function WorkoutDetail() {
  const { jobId = "", date = "" } = useParams();
  const navigate = useNavigate();
  const { data } = usePlanJob(jobId);
  const ref = useRef<HTMLDialogElement>(null);
  const headingId = useId();
  const day = data?.result?.days.find((d) => d.date === date && d.sport !== "rest");

  const close = useCallback(() => {
    // Close the modal first: while it is open the rest of the page is inert,
    // so the opening link cannot take focus back.
    ref.current?.close();
    void navigate("..");
    // Focus the opening day link once the plan view has re-rendered.
    requestAnimationFrame(() => {
      const href = `/plans/${jobId}/days/${date}`;
      const link = Array.from(document.querySelectorAll<HTMLAnchorElement>("a")).find(
        (a) => a.getAttribute("href") === href,
      );
      link?.focus();
    });
  }, [navigate, jobId, date]);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (!dialog.open) dialog.showModal();
    const onCancel = (e: Event) => {
      e.preventDefault();
      close();
    };
    dialog.addEventListener("cancel", onCancel);
    return () => {
      dialog.removeEventListener("cancel", onCancel);
      dialog.close();
    };
  }, [close]);

  const closeButton = (
    <button
      type="button"
      onClick={close}
      className="rounded border border-gray-400 bg-white px-3 py-1.5 text-sm font-medium hover:bg-gray-100"
    >
      Close
    </button>
  );

  return (
    <dialog
      ref={ref}
      aria-labelledby={headingId}
      className="m-auto w-[min(40rem,calc(100vw-2rem))] rounded-lg border border-gray-300 p-4 backdrop:bg-black/40"
    >
      {day ? (
        <div className="space-y-3">
          <h2 id={headingId} className="text-lg font-semibold">
            {day.name}
          </h2>
          <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
            <span>{formatDay(day.date)}</span>
            <SportBadge sport={day.sport} />
            <span>{formatMinutes(day.duration_min)}</span>
          </p>
          {/* Scrolls sideways on narrow screens, so it must be reachable by keyboard (axe: scrollable-region-focusable). */}
          {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex */}
          <div className="overflow-x-auto" role="region" aria-label="Segments" tabIndex={0}>
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-gray-300">
                  <th className="py-1 pr-3">Segment</th>
                  <th className="py-1 pr-3">Repeats</th>
                  <th className="py-1 pr-3">Duration/Distance</th>
                  <th className="py-1">Target</th>
                </tr>
              </thead>
              <tbody>
                {day.segments_absolute.map((s, i) => (
                  <tr key={String(i)} className="border-b border-gray-100">
                    <td className="py-1 pr-3">{s.label}</td>
                    <td className="py-1 pr-3">{s.repeats > 1 ? `${String(s.repeats)} ×` : ""}</td>
                    <td className="py-1 pr-3">{segmentSize(s)}</td>
                    <td className="py-1">{s.target}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {closeButton}
        </div>
      ) : (
        <div className="space-y-3">
          <h2 id={headingId} className="text-lg font-semibold">
            {isIsoDate(date) ? formatDay(date) : "No workout"}
          </h2>
          <p>No workout on this day.</p>
          {closeButton}
        </div>
      )}
    </dialog>
  );
}
