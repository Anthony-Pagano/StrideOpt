/**
 * How the app plans. `jobs` (the default): `POST /api/plans` starts a job and the plan page
 * polls it, as a local server-mode API and the mock do. `sync`: one `POST /api/plans/run`
 * returns the finished plan, which the browser keeps (`VITE_API_MODE=sync`, the live build).
 */
export type ApiMode = "jobs" | "sync";

export function apiMode(): ApiMode {
  return import.meta.env.VITE_API_MODE === "sync" ? "sync" : "jobs";
}

export function isSyncMode(): boolean {
  return apiMode() === "sync";
}
