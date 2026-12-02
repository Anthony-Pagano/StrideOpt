import { ErrorAlert } from "./ErrorAlert";

/** An error alert with a "Try again" button for a failed load. */
export function RetryAlert({
  error,
  onRetry,
}: {
  error: unknown;
  onRetry: () => void;
}) {
  return (
    <div className="space-y-2">
      <ErrorAlert error={error} />
      <button
        type="button"
        onClick={onRetry}
        className="rounded border border-gray-400 px-3 py-1"
      >
        Try again
      </button>
    </div>
  );
}
