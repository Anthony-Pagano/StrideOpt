import { delay, http, HttpResponse, type RequestHandler } from "msw";
import type {
  Day,
  EventSummary,
  JobCreated,
  JobStatus,
  PlanResult,
  PlanRun,
} from "../api/types";
import { addDays } from "../lib/dates";
import { demoPlanFor, MOCK_EVENTS, MOCK_STRATA } from "./data";
import { mockOutcome, mockTimeline } from "./timeline";

const FAILED_AT_MS = 2500;
const FAILED_PROGRESS = 0.6;
const FAILED_ERROR = "mock: no feasible schedule";
const RUN_FAILED_ERROR = "no feasible schedule: mock";
const POSTED_UID_PREFIX = "posted-plan";

interface MockJob {
  createdAt: number;
  eventId: string;
  /** The precomputed plan for the race's distance, served as it is; null for a failing job. */
  plan: PlanResult | null;
}

function detail(status: number, message: string): Response {
  return HttpResponse.json({ detail: message }, { status });
}

function readGoal(body: unknown): { eventId: unknown; goalSeconds: unknown } | null {
  if (typeof body !== "object" || body === null) return null;
  const fields = body as Record<string, unknown>;
  return { eventId: fields.goal_event_id, goalSeconds: fields.goal_time_seconds };
}

function csvField(value: string): string {
  return /[",\r\n]/.test(value) ? `"${value.replace(/"/g, '""')}"` : value;
}

function toCsv(days: Day[]): string {
  const rows = [
    "date,sport,workout,duration_min",
    ...days.map((d) =>
      [d.date, d.sport, csvField(d.name), String(d.duration_min)].join(","),
    ),
  ];
  return rows.join("\n") + "\n";
}

function icsText(value: string): string {
  return value.replace(/\\/g, "\\\\").replace(/;/g, "\\;").replace(/,/g, "\\,");
}

function icsDate(date: string): string {
  return date.replace(/-/g, "");
}

function icsStamp(ms: number): string {
  return new Date(ms).toISOString().replace(/[-:]/g, "").replace(/\.\d{3}/, "");
}

function toIcs(jobId: string, days: Day[], stampMs: number): string {
  const stamp = icsStamp(stampMs);
  const lines = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//StrideOpt//Mock//EN",
    "CALSCALE:GREGORIAN",
  ];
  for (const d of days) {
    if (d.sport === "rest") continue;
    lines.push(
      "BEGIN:VEVENT",
      `UID:${jobId}-${icsDate(d.date)}@strideopt`,
      `DTSTAMP:${stamp}`,
      `DTSTART;VALUE=DATE:${icsDate(d.date)}`,
      `DTEND;VALUE=DATE:${icsDate(addDays(d.date, 1))}`,
      `SUMMARY:${icsText(d.name)}`,
      "END:VEVENT",
    );
  }
  lines.push("END:VCALENDAR");
  return lines.map((l) => `${l}\r\n`).join("");
}

/**
 * The events `GET /api/events` lists, as the real API does: with `all`, every event,
 * generic first; otherwise the generic ones, or every event when none is generic.
 */
export function listEvents(events: EventSummary[], all: boolean): EventSummary[] {
  const generic = events.filter((e) => e.generic);
  if (all) return [...generic, ...events.filter((e) => !e.generic)];
  return generic.length > 0 ? generic : events;
}

async function readJson(request: Request): Promise<unknown> {
  try {
    return await request.json();
  } catch {
    return null;
  }
}

/** Enough of a `PlanResultOut` for the mock's exports: its days. */
function isPlanResult(body: unknown): body is PlanResult {
  return typeof body === "object" && body !== null && Array.isArray((body as PlanResult).days);
}

/**
 * Reads a plan request (`POST /api/plans` or `/api/plans/run`) as the mock checks it: its race,
 * and the outcome its goal time triggers; or the 422 the API would answer.
 */
async function readPlanRequest(
  request: Request,
): Promise<{ event: EventSummary; outcome: "plan" | "failed" } | Response> {
  const fields = readGoal(await readJson(request));
  if (!fields || typeof fields.goalSeconds !== "number") {
    return detail(422, "body: mock could not read goal_time_seconds");
  }
  const event = MOCK_EVENTS.find((e) => e.id === fields.eventId);
  if (!event) return detail(422, "goal_event_id: unknown event");
  const outcome = mockOutcome(fields.goalSeconds);
  if (outcome === "invalid") {
    return detail(422, "goal_time_seconds: mock validation error");
  }
  return { event, outcome };
}

const DEMO_JOB_PREFIX = "demo-";

/** A plan job's id: derived from the race's distance (event type), as in `demo-marathon`. */
function demoJobId(eventType: string): string {
  return `${DEMO_JOB_PREFIX}${eventType}`;
}

/**
 * The finished job a demo id stands for when this page never created it (a reloaded or shared
 * link): the distance's precomputed plan, for the generic race of that distance; else undefined.
 */
function demoJobFromId(jobId: string): MockJob | undefined {
  if (!jobId.startsWith(DEMO_JOB_PREFIX)) return undefined;
  const eventType = jobId.slice(DEMO_JOB_PREFIX.length);
  const event = MOCK_EVENTS.find((e) => e.generic && e.event_type === eventType);
  if (!event) return undefined;
  return { createdAt: Number.NEGATIVE_INFINITY, eventId: event.id, plan: demoPlanFor(event) };
}

/**
 * The mock API: the real paths under `baseUrl`, with the same status codes and
 * `{"detail": string}` errors. A done job's result is the optimiser's precomputed plan for
 * the race's distance, unaltered: the visitor's profile only picks the race. Jobs live in memory
 * inside this closure, and their status follows `mockTimeline` from `now()` at creation. A plan
 * job's id comes from its distance (`demo-<event type>`), so a link to it survives a reload: in a
 * page that did not create it, that id is the distance's finished plan. A failing (:02) job gets
 * a random id and lives only in the page. For sync mode, `POST /api/plans/run` answers after
 * `runDelayMs` with the same precomputed plan (a :02 goal gets 422 "no feasible schedule: …"), and
 * `POST /api/exports/plan.{kind}` turns a posted plan into the same files as a job's exports.
 */
export function createHandlers(opts: {
  baseUrl: string;
  now?: () => number;
  /** How long `POST /api/plans/run` takes to answer (the browser mock waits, so it can be seen). */
  runDelayMs?: number;
}): RequestHandler[] {
  const base = opts.baseUrl.replace(/\/+$/, "");
  const now = opts.now ?? Date.now;
  const runDelayMs = opts.runDelayMs ?? 0;
  const jobs = new Map<string, MockJob>();

  function findJob(jobId: string): MockJob | undefined {
    return jobs.get(jobId) ?? demoJobFromId(jobId);
  }

  function statusOf(jobId: string, job: MockJob): JobStatus {
    const elapsed = now() - job.createdAt;
    if (job.plan === null && elapsed >= FAILED_AT_MS) {
      return {
        job_id: jobId,
        goal_event_id: job.eventId,
        status: "failed",
        progress: FAILED_PROGRESS,
        error: FAILED_ERROR,
        result: null,
      };
    }
    const { status, progress } = mockTimeline(elapsed);
    return {
      job_id: jobId,
      goal_event_id: job.eventId,
      status,
      progress,
      error: null,
      result: status === "done" ? job.plan : null,
    };
  }

  function exportResponse(
    jobId: string,
    kind: "csv" | "ics",
  ): Response {
    const job = findJob(jobId);
    if (!job) return detail(404, "plan not found");
    const result = statusOf(jobId, job).result;
    if (!result) return detail(409, "plan is not finished");
    const headers = {
      "Content-Type": kind === "csv" ? "text/csv; charset=utf-8" : "text/calendar; charset=utf-8",
      "Content-Disposition": `attachment; filename="strideopt-plan-${jobId}.${kind}"`,
    };
    const body = kind === "csv" ? toCsv(result.days) : toIcs(jobId, result.days, now());
    return new HttpResponse(body, { status: 200, headers });
  }

  /**
   * A posted plan's export, as `POST /api/exports/plan.{kind}` answers it: the same file as a
   * job's export, named `strideopt-plan.{kind}`.
   */
  function postedExportResponse(body: unknown, kind: "csv" | "ics"): Response {
    if (!isPlanResult(body)) return detail(422, "body: mock could not read the plan");
    const headers = {
      "Content-Type": kind === "csv" ? "text/csv; charset=utf-8" : "text/calendar; charset=utf-8",
      "Content-Disposition": `attachment; filename="strideopt-plan.${kind}"`,
    };
    const file =
      kind === "csv" ? toCsv(body.days) : toIcs(POSTED_UID_PREFIX, body.days, now());
    return new HttpResponse(file, { status: 200, headers });
  }

  return [
    http.get(`${base}/api/health`, () => HttpResponse.json({ status: "ok" })),

    http.get(`${base}/api/events`, ({ request }) => {
      const all = new URL(request.url).searchParams.get("all") ?? "false";
      if (all !== "true" && all !== "false") {
        return detail(422, "all: must be true or false");
      }
      return HttpResponse.json(listEvents(MOCK_EVENTS, all === "true"));
    }),

    http.get<{ eventId: string }>(`${base}/api/events/:eventId/strata`, ({ params }) => {
      if (!MOCK_EVENTS.some((e) => e.id === params.eventId)) {
        return detail(404, `unknown event '${params.eventId}'`);
      }
      return HttpResponse.json(MOCK_STRATA);
    }),

    http.post(`${base}/api/plans`, async ({ request }) => {
      const read = await readPlanRequest(request);
      if (read instanceof Response) return read;
      const { event, outcome } = read;
      const failed = outcome === "failed";
      const jobId = failed ? crypto.randomUUID() : demoJobId(event.event_type);
      jobs.set(jobId, {
        createdAt: now(),
        eventId: event.id,
        plan: failed ? null : demoPlanFor(event),
      });
      const created: JobCreated = { job_id: jobId };
      return HttpResponse.json(created, { status: 202 });
    }),

    http.post(`${base}/api/plans/run`, async ({ request }) => {
      const read = await readPlanRequest(request);
      if (read instanceof Response) return read;
      const { event, outcome } = read;
      if (runDelayMs > 0) await delay(runDelayMs);
      if (outcome === "failed") return detail(422, RUN_FAILED_ERROR);
      const run: PlanRun = { goal_event_id: event.id, result: demoPlanFor(event) };
      return HttpResponse.json(run);
    }),

    http.post(`${base}/api/exports/plan.csv`, async ({ request }) =>
      postedExportResponse(await readJson(request), "csv"),
    ),

    http.post(`${base}/api/exports/plan.ics`, async ({ request }) =>
      postedExportResponse(await readJson(request), "ics"),
    ),

    http.get<{ jobId: string }>(`${base}/api/plans/:jobId/export.csv`, ({ params }) =>
      exportResponse(params.jobId, "csv"),
    ),

    http.get<{ jobId: string }>(`${base}/api/plans/:jobId/export.ics`, ({ params }) =>
      exportResponse(params.jobId, "ics"),
    ),

    http.get<{ jobId: string }>(`${base}/api/plans/:jobId`, ({ params }) => {
      const job = findJob(params.jobId);
      if (!job) return detail(404, "plan not found");
      return HttpResponse.json(statusOf(params.jobId, job));
    }),
  ];
}
