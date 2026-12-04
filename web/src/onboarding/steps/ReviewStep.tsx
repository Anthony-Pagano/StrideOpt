import { useEffect, useRef, type ReactNode } from "react";
import { Link, useNavigate } from "react-router";
import { ApiError } from "../../api/client";
import { useCreatePlan, useEvents, useRunPlan } from "../../api/queries";
import type { Profile } from "../../api/types";
import { isSyncMode } from "../../app/apiMode";
import { FailedView } from "../../generating/FailedScreen";
import { PlanningScreen } from "../../generating/PlanningScreen";
import { classifyRunError } from "../../generating/runErrors";
import { fieldSentence } from "../../lib/field";
import { formatClock, formatSegmentDuration } from "../../lib/format";
import { savePlan } from "../../plan/planStore";
import { ErrorAlert } from "../../ui/ErrorAlert";
import { buildProfile } from "../profile";
import {
  isComplete,
  STEP_TITLES,
  useWizard,
  type BenchmarksData,
  type StepId,
} from "../state";
import { WizardLayout, type StepErrorState } from "../WizardLayout";

const FORM_ID = "review-form";
const NOT_PROVIDED = "Not provided";

function Section({ step, children }: { step: StepId; children: ReactNode }) {
  const title = STEP_TITLES[step];
  return (
    <section className="space-y-2 rounded border border-slate-300 p-4">
      <div className="flex items-center justify-between">
        <h2 className="text-base font-semibold">{title}</h2>
        <Link
          to={`/setup/${step}`}
          aria-label={`Edit ${title}`}
          className="text-sm text-blue-800 underline"
        >
          Edit
        </Link>
      </div>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
        {children}
      </dl>
    </section>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <>
      <dt className="text-slate-600">{label}</dt>
      <dd>{value}</dd>
    </>
  );
}

function bikeText(b: BenchmarksData["bike"]): string {
  if (!b) return NOT_PROVIDED;
  return `${b.kind === "ftp" ? "FTP" : "20-minute power"} ${String(b.watts)} W`;
}
function runText(r: BenchmarksData["run"]): string {
  if (!r) return NOT_PROVIDED;
  return `${r.kind === "5k" ? "5 km" : "10 km"} in ${formatSegmentDuration(r.seconds)}`;
}
function swimText(s: BenchmarksData["swim"]): string {
  if (!s) return NOT_PROVIDED;
  return `400 m in ${formatSegmentDuration(s.t400)}, 200 m in ${formatSegmentDuration(s.t200)}`;
}

export function ReviewStep() {
  const { data } = useWizard();
  const navigate = useNavigate();
  const events = useEvents();
  const sync = isSyncMode();
  const create = useCreatePlan();
  const run = useRunPlan();
  const runFailure = run.isError ? classifyRunError(run.error).kind : null;
  const pending = sync ? run.isPending : create.isPending;
  const alertBox = useRef<HTMLDivElement>(null);
  const error = sync ? (runFailure === "form" ? run.error : null) : create.error;
  useEffect(() => {
    if (error) alertBox.current?.focus();
  }, [error]);

  // Sync mode: one request plans; the plan is kept in this browser and shown from there.
  const runPlan = (profile: Profile) => {
    run.mutate(profile, {
      onSuccess: (plan) => {
        const { id } = savePlan(plan);
        void navigate(`/plans/${id}`);
      },
      onError: (e) => {
        const failure = classifyRunError(e);
        if (failure.kind === "step") {
          const state: StepErrorState = { apiError: e.message };
          void navigate(`/setup/${failure.step}`, { state });
        }
      },
    });
  };

  if (sync && run.isPending) {
    return (
      <PlanningScreen
        onCancel={run.cancel}
      />
    );
  }
  const onFailedScreen =
    runFailure === "failed" || runFailure === "infeasible" || runFailure === "timeout";
  if (sync && onFailedScreen) {
    const profile = run.variables;
    const message = run.error instanceof ApiError ? run.error.message : "Something went wrong.";
    // The same answers cannot give a schedule (infeasible), or will likely time out again
    // (timeout): offer a way back to them, the only way out for the former.
    const changeAnswers =
      runFailure === "failed" ? null : (
        <button
          type="button"
          onClick={() => {
            run.reset();
          }}
          className="rounded bg-blue-700 px-4 py-2 text-white"
        >
          Change my answers
        </button>
      );
    return (
      <FailedView
        error={message}
        onTryAgain={
          runFailure === "infeasible"
            ? undefined
            : () => {
                if (profile) runPlan(profile);
              }
        }
      >
        {changeAnswers}
      </FailedView>
    );
  }

  if (!isComplete(data)) return null;
  const { goal, dates, hours, athlete, benchmarks, recent } = data;
  const event = events.data?.find((e) => e.id === goal.eventId);
  const eventName = event?.name ?? goal.eventId;
  const field = event ? fieldSentence(event) : null;

  const onSubmit = () => {
    if (sync) {
      runPlan(buildProfile(data));
      return;
    }
    create.mutate(buildProfile(data), {
      onSuccess: (job) => {
        void navigate(`/plans/${job.job_id}`);
      },
    });
  };

  return (
    <WizardLayout
      step="review"
      title={STEP_TITLES.review}
      formId={FORM_ID}
      onBack={() => {
        void navigate("/setup/recent");
      }}
      nextLabel={pending ? "Generating…" : "Generate plan"}
      nextDisabled={pending}
    >
      <form
        id={FORM_ID}
        noValidate
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          onSubmit();
        }}
      >
        <Section step="goal">
          <Row label="Race" value={eventName} />
          {field !== null ? (
            <dd className="col-start-2 text-slate-600">{field}</dd>
          ) : null}
          <Row label="Goal time" value={formatClock(goal.goalSeconds)} />
        </Section>
        <Section step="dates">
          <Row label="Block start" value={dates.start} />
          <Row label="Race date" value={dates.race} />
        </Section>
        <Section step="hours">
          <Row
            label="Weekly hours ceiling"
            value={`${String(hours.ceiling)} h`}
          />
        </Section>
        <Section step="athlete">
          <Row
            label="Gender"
            value={athlete.gender === "male" ? "Male" : "Female"}
          />
          <Row label="Age group" value={athlete.ageGroup} />
        </Section>
        <Section step="benchmarks">
          {benchmarks.bike !== undefined ? (
            <Row label="Bike" value={bikeText(benchmarks.bike)} />
          ) : null}
          {benchmarks.run !== undefined ? (
            <Row label="Run" value={runText(benchmarks.run)} />
          ) : null}
          {benchmarks.swim !== undefined ? (
            <Row label="Swim" value={swimText(benchmarks.swim)} />
          ) : null}
        </Section>
        <Section step="recent">
          {recent.swim !== undefined ? (
            <Row label="Swim" value={`${String(recent.swim)} h per week`} />
          ) : null}
          {recent.bike !== undefined ? (
            <Row label="Bike" value={`${String(recent.bike)} h per week`} />
          ) : null}
          {recent.run !== undefined ? (
            <Row label="Run" value={`${String(recent.run)} h per week`} />
          ) : null}
        </Section>
        {error ? (
          <div ref={alertBox} tabIndex={-1} className="focus:outline-none">
            <ErrorAlert error={error} />
          </div>
        ) : null}
      </form>
    </WizardLayout>
  );
}
