import { ApiError } from "../api/client";

export function ErrorAlert({ error }: { error: unknown }) {
  const message = error instanceof ApiError ? error.message : "Something went wrong.";
  return (
    <div role="alert" className="rounded border border-red-300 bg-red-50 px-3 py-2 text-red-900">
      {message}
    </div>
  );
}
