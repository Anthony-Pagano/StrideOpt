import { useState } from "react";
import type { ExportKind as Kind } from "../api/client";
import { ErrorAlert } from "../ui/ErrorAlert";

const BUTTONS: { kind: Kind; label: string }[] = [
  { kind: "csv", label: "Download CSV" },
  { kind: "ics", label: "Download calendar (.ics)" },
];

/** The CSV and calendar downloads; `download` fetches and saves one. */
export function ExportButtons({ download }: { download: (kind: Kind) => Promise<void> }) {
  const [busy, setBusy] = useState<Record<Kind, boolean>>({ csv: false, ics: false });
  const [error, setError] = useState<unknown>(null);

  async function run(kind: Kind) {
    setBusy((b) => ({ ...b, [kind]: true }));
    setError(null);
    try {
      await download(kind);
    } catch (e) {
      setError(e);
    } finally {
      setBusy((b) => ({ ...b, [kind]: false }));
    }
  }

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-2">
        {BUTTONS.map(({ kind, label }) => (
          <button
            key={kind}
            type="button"
            disabled={busy[kind]}
            onClick={() => void run(kind)}
            className="rounded border border-gray-400 bg-white px-3 py-1.5 text-sm font-medium text-gray-900 hover:bg-gray-100 disabled:opacity-50"
          >
            {label}
          </button>
        ))}
      </div>
      {error !== null && <ErrorAlert error={error} />}
    </div>
  );
}
