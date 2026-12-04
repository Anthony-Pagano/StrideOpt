import { isSyncMode } from "../app/apiMode";
import type { CapField, PlanResult } from "./types";

export function apiBaseUrl(): string {
  const raw: unknown = import.meta.env.VITE_API_BASE_URL;
  const base = typeof raw === "string" && raw !== "" ? raw : "http://localhost:8000";
  return base.replace(/\/+$/, "");
}

export class ApiError extends Error {
  readonly status: number | null;
  /** The input a deployment's cap refused (a `POST /api/plans/run` 422 names it). */
  readonly field: CapField | undefined;

  constructor(message: string, status: number | null, field?: CapField) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.field = field;
  }
}

const CAP_FIELDS: readonly string[] = ["block_weeks", "weekly_hours"] satisfies CapField[];

function isCapField(value: unknown): value is CapField {
  return typeof value === "string" && CAP_FIELDS.includes(value);
}

const EXPORT_NOT_FOUND = "This plan doesn't exist or has expired.";
// Vercel's rate limit (10 plan requests per IP address in 10 minutes, docs/deploying.md) answers
// 429 with a body of its own, not `{"detail": ...}`.
export const TOO_MANY_REQUESTS =
  "Too many plans have been requested from your connection recently. The limit resets within " +
  "10 minutes; please try again then.";
// Sync mode is the live site, whose visitors cannot start the API. Vercel's 429 carries no CORS
// headers, so a rate-limited browser sees a network error: the message names that cause too.
export const PLANNER_UNREACHABLE =
  "Couldn't reach the planner. It may be busy, or too many plans were requested from your " +
  "connection recently (the limit resets within 10 minutes). Please try again shortly.";

async function request(url: string, init: RequestInit): Promise<Response> {
  try {
    return await fetch(url, init);
  } catch {
    const message = isSyncMode()
      ? PLANNER_UNREACHABLE
      : `Can't reach the StrideOpt API at ${apiBaseUrl()}. Is it running?`;
    throw new ApiError(message, null);
  }
}

async function errorFromResponse(res: Response, notFoundMessage?: string): Promise<ApiError> {
  const status = res.status;
  if (status === 500) {
    return new ApiError("The server had a problem. Please try again.", status);
  }
  if (status === 429) return new ApiError(TOO_MANY_REQUESTS, status);
  if (status === 404 && notFoundMessage !== undefined) {
    return new ApiError(notFoundMessage, status);
  }
  let detail: unknown;
  let field: unknown;
  try {
    const body: unknown = await res.json();
    if (typeof body === "object" && body !== null && "detail" in body) {
      detail = body.detail;
      if ("field" in body) field = body.field;
    }
  } catch {
    // Non-JSON body: fall through to the HTTP-status message.
  }
  if (typeof detail === "string") {
    return new ApiError(detail, status, isCapField(field) ? field : undefined);
  }
  return new ApiError(`Unexpected response from the server (HTTP ${String(status)}).`, status);
}

export async function apiFetch<T>(
  path: string,
  init: RequestInit & { notFoundMessage?: string } = {},
): Promise<T> {
  const { notFoundMessage, ...rest } = init;
  const headers = new Headers(rest.headers);
  headers.set("Accept", "application/json");
  if (rest.body !== undefined && rest.body !== null) {
    headers.set("Content-Type", "application/json");
  }
  const res = await request(`${apiBaseUrl()}${path}`, { ...rest, headers });
  if (!res.ok) throw await errorFromResponse(res, notFoundMessage);
  if (res.status === 204) return undefined as T;
  try {
    return (await res.json()) as T;
  } catch {
    throw new ApiError(
      `Unexpected response from the server (HTTP ${String(res.status)}).`,
      res.status,
    );
  }
}

export type ExportKind = "csv" | "ics";

/** Saves a response body as a file named `name`. */
async function saveResponse(res: Response, name: string): Promise<void> {
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

/** Downloads a finished job's export (`GET /api/plans/{id}/export.{kind}`). */
export async function downloadExport(jobId: string, kind: ExportKind): Promise<void> {
  const res = await request(
    `${apiBaseUrl()}/api/plans/${encodeURIComponent(jobId)}/export.${kind}`,
    {},
  );
  if (!res.ok) throw await errorFromResponse(res, EXPORT_NOT_FOUND);
  await saveResponse(res, `strideopt-plan-${jobId}.${kind}`);
}

/**
 * Downloads the export of a plan the browser keeps, by posting the plan to
 * `POST /api/exports/plan.{kind}`; the file is named after the plan's id, as a job's is.
 */
export async function downloadPlanExport(
  planId: string,
  result: PlanResult,
  kind: ExportKind,
): Promise<void> {
  const res = await request(`${apiBaseUrl()}/api/exports/plan.${kind}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(result),
  });
  if (!res.ok) throw await errorFromResponse(res);
  await saveResponse(res, `strideopt-plan-${planId}.${kind}`);
}
