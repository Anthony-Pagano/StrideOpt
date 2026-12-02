import { zodResolver } from "@hookform/resolvers/zod";
import type { ReactNode } from "react";
import { useForm, useWatch, type UseFormRegisterReturn } from "react-hook-form";
import { useNavigate } from "react-router";
import { formatSegmentDuration, parseClock } from "../../lib/format";
import { ErrorAlert } from "../../ui/ErrorAlert";
import { RetryAlert } from "../../ui/RetryAlert";
import { Field, inputClass } from "../Field";
import { benchmarksFormSchema, type BenchmarksForm } from "../schemas";
import {
  STEP_TITLES,
  useWizard,
  type BenchmarksData,
  type InScopeSport,
} from "../state";
import { WizardLayout } from "../WizardLayout";
import { useScope } from "./useScope";

const FORM_ID = "benchmarks-form";
const TITLE = STEP_TITLES.benchmarks;

export function BenchmarksStep() {
  const { events, sports } = useScope();
  const navigate = useNavigate();
  if (events.data === undefined) {
    return (
      <WizardLayout
        step="benchmarks"
        title={TITLE}
        formId={FORM_ID}
        onBack={() => {
          void navigate("/setup/athlete");
        }}
        nextDisabled
      >
        {events.isError ? (
          <RetryAlert
            error={events.error}
            onRetry={() => void events.refetch()}
          />
        ) : (
          <p>Loading…</p>
        )}
      </WizardLayout>
    );
  }
  return (
    <BenchmarksForm_
      sports={sports}
      error={events.isError ? events.error : null}
    />
  );
}

function toForm(
  saved: BenchmarksData | undefined,
  sports: InScopeSport[],
): BenchmarksForm {
  const form: BenchmarksForm = {};
  if (sports.includes("bike")) {
    const b = saved?.bike;
    form.bike = {
      missing: b === null,
      kind: b?.kind ?? "ftp",
      watts: b ? String(b.watts) : "",
    };
  }
  if (sports.includes("run")) {
    const r = saved?.run;
    form.run = {
      missing: r === null,
      kind: r?.kind ?? "5k",
      time: r ? formatSegmentDuration(r.seconds) : "",
    };
  }
  if (sports.includes("swim")) {
    const s = saved?.swim;
    form.swim = {
      missing: s === null,
      t400: s ? formatSegmentDuration(s.t400) : "",
      t200: s ? formatSegmentDuration(s.t200) : "",
    };
  }
  return form;
}

/** Converts validated form values; null if a value does not parse. */
function fromForm(
  values: BenchmarksForm,
  sports: InScopeSport[],
): BenchmarksData | null {
  const out: BenchmarksData = {};
  const { bike, run, swim } = values;
  if (sports.includes("bike") && bike) {
    const watts = Number(bike.watts);
    if (bike.missing) out.bike = null;
    else if (!Number.isFinite(watts) || watts <= 0) return null;
    else out.bike = { kind: bike.kind, watts };
  }
  if (sports.includes("run") && run) {
    const seconds = parseClock(run.time);
    if (run.missing) out.run = null;
    else if (seconds === null) return null;
    else out.run = { kind: run.kind, seconds };
  }
  if (sports.includes("swim") && swim) {
    const t400 = parseClock(swim.t400);
    const t200 = parseClock(swim.t200);
    if (swim.missing) out.swim = null;
    else if (t400 === null || t200 === null) return null;
    else out.swim = { t400, t200 };
  }
  return out;
}

function SportFieldset({
  legend,
  missingLabel,
  missingProps,
  missing,
  children,
}: {
  legend: string;
  missingLabel: string;
  missingProps: UseFormRegisterReturn;
  missing: boolean;
  children: ReactNode;
}) {
  return (
    <fieldset className="space-y-3 rounded border border-slate-300 p-4">
      <legend className="px-1 text-base font-semibold">{legend}</legend>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" {...missingProps} />
        {missingLabel}
      </label>
      {missing ? null : children}
    </fieldset>
  );
}

function Radio({
  props,
  value,
  label,
}: {
  props: UseFormRegisterReturn;
  value: string;
  label: string;
}) {
  return (
    <label className="flex items-center gap-2 text-sm">
      <input type="radio" value={value} {...props} />
      {label}
    </label>
  );
}

function BenchmarksForm_({
  sports,
  error,
}: {
  sports: InScopeSport[];
  error: unknown;
}) {
  const { data, save } = useWizard();
  const navigate = useNavigate();
  const {
    register,
    handleSubmit,
    getValues,
    control,
    formState: { errors },
  } = useForm<BenchmarksForm>({
    resolver: zodResolver(benchmarksFormSchema(sports)),
    defaultValues: toForm(data.benchmarks, sports),
  });
  const bikeMissing = useWatch({ control, name: "bike.missing" }) ?? false;
  const runMissing = useWatch({ control, name: "run.missing" }) ?? false;
  const swimMissing = useWatch({ control, name: "swim.missing" }) ?? false;

  const onSubmit = (values: BenchmarksForm) => {
    const converted = fromForm(values, sports);
    if (converted === null) return;
    save("benchmarks", converted);
    void navigate("/setup/recent");
  };
  const onBack = () => {
    const parsed = benchmarksFormSchema(sports).safeParse(getValues());
    if (parsed.success) {
      const converted = fromForm(parsed.data, sports);
      if (converted) save("benchmarks", converted);
    }
    void navigate("/setup/athlete");
  };

  return (
    <WizardLayout
      step="benchmarks"
      title={TITLE}
      formId={FORM_ID}
      onBack={onBack}
    >
      {error ? <ErrorAlert error={error} /> : null}
      <form
        id={FORM_ID}
        onSubmit={(e) => void handleSubmit(onSubmit)(e)}
        noValidate
        className="space-y-4"
      >
        {sports.includes("bike") ? (
          <SportFieldset
            legend="Bike"
            missingLabel="I don't have a bike benchmark"
            missingProps={register("bike.missing")}
            missing={bikeMissing}
          >
            <div className="flex gap-4">
              <Radio props={register("bike.kind")} value="ftp" label="FTP" />
              <Radio
                props={register("bike.kind")}
                value="twenty_min"
                label="20-minute power"
              />
            </div>
            <Field
              id="bench-bike-watts"
              label="Power (watts)"
              error={errors.bike?.watts?.message}
            >
              {(props) => (
                <input
                  {...props}
                  {...register("bike.watts")}
                  type="number"
                  inputMode="numeric"
                  className={inputClass}
                />
              )}
            </Field>
          </SportFieldset>
        ) : null}
        {sports.includes("run") ? (
          <SportFieldset
            legend="Run"
            missingLabel="I don't have a run benchmark"
            missingProps={register("run.missing")}
            missing={runMissing}
          >
            <div className="flex gap-4">
              <Radio props={register("run.kind")} value="5k" label="5 km" />
              <Radio props={register("run.kind")} value="10k" label="10 km" />
            </div>
            <Field
              id="bench-run-time"
              label="Run time"
              hint="mm:ss or h:mm:ss"
              error={errors.run?.time?.message}
            >
              {(props) => (
                <input
                  {...props}
                  {...register("run.time")}
                  type="text"
                  autoComplete="off"
                  className={inputClass}
                />
              )}
            </Field>
          </SportFieldset>
        ) : null}
        {sports.includes("swim") ? (
          <SportFieldset
            legend="Swim"
            missingLabel="I don't have a swim benchmark"
            missingProps={register("swim.missing")}
            missing={swimMissing}
          >
            <Field
              id="bench-swim-400"
              label="400 m time"
              hint="mm:ss"
              error={errors.swim?.t400?.message}
            >
              {(props) => (
                <input
                  {...props}
                  {...register("swim.t400")}
                  type="text"
                  autoComplete="off"
                  className={inputClass}
                />
              )}
            </Field>
            <Field
              id="bench-swim-200"
              label="200 m time"
              hint="mm:ss"
              error={errors.swim?.t200?.message}
            >
              {(props) => (
                <input
                  {...props}
                  {...register("swim.t200")}
                  type="text"
                  autoComplete="off"
                  className={inputClass}
                />
              )}
            </Field>
          </SportFieldset>
        ) : null}
        {errors.form?.message ? (
          <p role="alert" className="text-sm text-red-800">
            {errors.form.message}
          </p>
        ) : null}
      </form>
    </WizardLayout>
  );
}
