import { http, HttpResponse, type RequestHandler } from "msw";
import type { Day, EventSummary, JobCreated, JobStatus, PlanResult } from "../api/types";
import { addDays } from "../lib/dates";
import { MOCK_EVENTS, MOCK_STRATA, samplePlansFor, type SamplePlans } from "./data";
import { anchorResult, mockOutcome, mockTimeline } from "./timeline";

const FAILED_AT_MS = 2500;
const FAILED_PROGRESS = 0.6;
const FAILED_ERROR = "mock: no feasible schedule";

interface MockJob {
  createdAt: number;
  eventId: string;
  plans: SamplePlans;
  goalSeconds: number;
  outcome: "qualified" | "not_qualified" | "failed";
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

/**
 * The mock API: the real paths under `baseUrl`, with the same status codes and
 * `{"detail": string}` errors. Jobs live in memory inside this closure, and their
 * status follows `mockTimeline` from `now()` at creation.
 */
export function createHandlers(opts: { baseUrl: string; now?: () => number }): RequestHandler[] {
  const base = opts.baseUrl.replace(/\/+$/, "");
  const now = opts.now ?? Date.now;
  const jobs = new Map<string, MockJob>();

  function resultOf(job: MockJob): PlanResult | null {
    if (job.outcome === "failed") return null;
    const fixture = job.outcome === "qualified" ? job.plans.qualified : job.plans.notQualified;
    return anchorResult(fixture, job.goalSeconds, job.outcome);
  }

  function statusOf(jobId: string, job: MockJob): JobStatus {
    const elapsed = now() - job.createdAt;
    if (job.outcome === "failed" && elapsed >= FAILED_AT_MS) {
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
      result: status === "done" ? resultOf(job) : null,
    };
  }

  function exportResponse(
    jobId: string,
    kind: "csv" | "ics",
  ): Response {
    const job = jobs.get(jobId);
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
      let body: unknown;
      try {
        body = await request.json();
      } catch {
        body = null;
      }
      const fields = readGoal(body);
      if (!fields || typeof fields.goalSeconds !== "number") {
        return detail(422, "body: mock could not read goal_time_seconds");
      }
      const event = MOCK_EVENTS.find((e) => e.id === fields.eventId);
      if (!event) return detail(422, "goal_event_id: unknown event");
      const outcome = mockOutcome(fields.goalSeconds);
      if (outcome === "invalid") {
        return detail(422, "goal_time_seconds: mock validation error");
      }
      const jobId = crypto.randomUUID();
      jobs.set(jobId, {
        createdAt: now(),
        eventId: event.id,
        plans: samplePlansFor(event),
        goalSeconds: fields.goalSeconds,
        outcome,
      });
      const created: JobCreated = { job_id: jobId };
      return HttpResponse.json(created, { status: 202 });
    }),

    http.get<{ jobId: string }>(`${base}/api/plans/:jobId/export.csv`, ({ params }) =>
      exportResponse(params.jobId, "csv"),
    ),

    http.get<{ jobId: string }>(`${base}/api/plans/:jobId/export.ics`, ({ params }) =>
      exportResponse(params.jobId, "ics"),
    ),

    http.get<{ jobId: string }>(`${base}/api/plans/:jobId`, ({ params }) => {
      const job = jobs.get(params.jobId);
      if (!job) return detail(404, "plan not found");
      return HttpResponse.json(statusOf(params.jobId, job));
    }),
  ];
}
