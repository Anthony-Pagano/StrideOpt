import type { Provenance } from "../api/types";

function renderValue(value: unknown): string {
  if (typeof value === "object" && value !== null) return JSON.stringify(value);
  return String(value);
}

/** `field`: the sentence on the field the plan's race is compared against, if known. */
export function ModelAssumptions({
  rows,
  field = null,
}: {
  rows: Provenance[];
  field?: string | null;
}) {
  return (
    <details className="rounded border border-gray-300 p-3">
      <summary className="cursor-pointer font-medium">Model assumptions</summary>
      <p className="mt-2 text-sm text-gray-700">
        For transparency about the model; not needed to follow your plan.
      </p>
      {field !== null ? <p className="mt-2 text-sm text-gray-700">{field}</p> : null}
      {/* Scrolls sideways on narrow screens, so it must be reachable by keyboard (axe: scrollable-region-focusable). */}
      <div
        className="mt-2 overflow-x-auto"
        role="region"
        aria-label="Model assumptions table"
        // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
        tabIndex={0}
      >
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-gray-300">
              <th className="py-1 pr-3">Parameter</th>
              <th className="py-1 pr-3">Value</th>
              <th className="py-1 pr-3">Status</th>
              <th className="py-1">Source</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.parameter} className="border-b border-gray-100 align-top">
                <td className="py-1 pr-3">{row.parameter}</td>
                <td className="py-1 pr-3 break-all">{renderValue(row.value)}</td>
                <td className="py-1 pr-3">{row.status}</td>
                <td className="py-1">{row.source}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
