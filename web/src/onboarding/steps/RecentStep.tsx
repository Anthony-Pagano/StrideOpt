import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { useNavigate } from "react-router";
import { ErrorAlert } from "../../ui/ErrorAlert";
import { RetryAlert } from "../../ui/RetryAlert";
import { Field, inputClass } from "../Field";
import { recentFormSchema, type RecentForm } from "../schemas";
import {
  STEP_TITLES,
  useWizard,
  type InScopeSport,
  type RecentData,
} from "../state";
import { WizardLayout } from "../WizardLayout";
import { useScope } from "./useScope";

const FORM_ID = "recent-form";
const TITLE = STEP_TITLES.recent;
const LABELS: Record<InScopeSport, string> = {
  swim: "Swim hours per week",
  bike: "Bike hours per week",
  run: "Run hours per week",
};

export function RecentStep() {
  const { events, sports } = useScope();
  const navigate = useNavigate();
  if (events.data === undefined) {
    return (
      <WizardLayout
        step="recent"
        title={TITLE}
        formId={FORM_ID}
        onBack={() => {
          void navigate("/setup/benchmarks");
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
    <RecentForm_
      sports={sports}
      error={events.isError ? events.error : null}
    />
  );
}

function toData(values: RecentForm, sports: InScopeSport[]): RecentData {
  const out: RecentData = {};
  for (const sport of sports) {
    const v = values[sport];
    if (v !== undefined) out[sport] = v;
  }
  return out;
}

function RecentForm_({
  sports,
  error,
}: {
  sports: InScopeSport[];
  error: unknown;
}) {
  const { data, save } = useWizard();
  const navigate = useNavigate();
  const schema = recentFormSchema(sports);
  const {
    register,
    handleSubmit,
    getValues,
    formState: { errors },
  } = useForm<RecentForm>({
    resolver: zodResolver(schema),
    // Left unset when empty, so valueAsNumber reads NaN rather than 0.
    defaultValues: { ...data.recent },
  });

  const onSubmit = (values: RecentForm) => {
    save("recent", toData(values, sports));
    void navigate("/setup/review");
  };
  const onBack = () => {
    const parsed = schema.safeParse(getValues());
    if (parsed.success) save("recent", toData(parsed.data, sports));
    void navigate("/setup/benchmarks");
  };

  return (
    <WizardLayout step="recent" title={TITLE} formId={FORM_ID} onBack={onBack}>
      {error ? <ErrorAlert error={error} /> : null}
      <form
        id={FORM_ID}
        onSubmit={(e) => void handleSubmit(onSubmit)(e)}
        noValidate
        className="space-y-4"
      >
        {sports.map((sport) => (
          <Field
            key={sport}
            id={`recent-${sport}`}
            label={LABELS[sport]}
            error={errors[sport]?.message}
          >
            {(props) => (
              <input
                {...props}
                {...register(sport, { valueAsNumber: true })}
                type="number"
                step={0.5}
                min={0}
                inputMode="decimal"
                className={inputClass}
              />
            )}
          </Field>
        ))}
      </form>
    </WizardLayout>
  );
}
