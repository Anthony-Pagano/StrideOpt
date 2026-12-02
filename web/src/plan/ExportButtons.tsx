import { useState } from "react";
import { downloadExport } from "../api/client";
import { ErrorAlert } from "../ui/ErrorAlert";

type Kind = "csv" | "ics";

const BUTTONS: { kind: Kind; label: string }[] = [
  { kind: "csv", label: "Download CSV" },
  { kind: "ics", label: "Download calendar (.ics)" },
];

export function ExportButtons({ jobId }: { jobId: string }) {
  const [busy, setBusy] = useState<Kind | null>(null);
  const [error, setError] = useState<unknown>(null);

  async function run(kind: Kind) {
    setBusy(kind);
    setError(null);
    try {
      await downloadExport(jobId, kind);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-2">
        {BUTTONS.map(({ kind, label }) => (
          <button
            key={kind}
            type="button"
            disabled={busy === kind}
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
