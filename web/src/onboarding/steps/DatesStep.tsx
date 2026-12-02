import { zodResolver } from "@hookform/resolvers/zod";
import { useForm, useWatch } from "react-hook-form";
import { useNavigate } from "react-router";
import { daysBetween, isIsoDate } from "../../lib/dates";
import { Field, inputClass } from "../Field";
import { datesFormSchema, type DatesForm } from "../schemas";
import { useWizard } from "../state";
import { WizardLayout } from "../WizardLayout";

const FORM_ID = "dates-form";

function plural(n: number, unit: string): string {
  return `${String(n)} ${unit}${n === 1 ? "" : "s"}`;
}

/** "16 weeks", "15 weeks 6 days"; null unless both dates are valid and the race is later. */
export function blockLength(start: string, race: string): string | null {
  if (!isIsoDate(start) || !isIsoDate(race)) return null;
  const days = daysBetween(start, race);
  if (days <= 0) return null;
  const weeks = Math.floor(days / 7);
  const rest = days % 7;
  const parts: string[] = [];
  if (weeks > 0) parts.push(plural(weeks, "week"));
  if (rest > 0) parts.push(plural(rest, "day"));
  return parts.join(" ");
}

export function DatesStep() {
  const { data, save } = useWizard();
  const navigate = useNavigate();
  const {
    register,
    handleSubmit,
    getValues,
    control,
    formState: { errors },
  } = useForm<DatesForm>({
    resolver: zodResolver(datesFormSchema),
    defaultValues: {
      start: data.dates?.start ?? "",
      race: data.dates?.race ?? "",
    },
  });
  const [start, race] = useWatch({
    control,
    name: ["start", "race"],
  });
  const length = blockLength(start, race);

  const onSubmit = (values: DatesForm) => {
    save("dates", values);
    void navigate("/setup/hours");
  };
  const onBack = () => {
    const parsed = datesFormSchema.safeParse(getValues());
    if (parsed.success) save("dates", parsed.data);
    void navigate("/setup/goal");
  };

  return (
    <WizardLayout
      step="dates"
      title="Training block"
      formId={FORM_ID}
      onBack={onBack}
    >
      <form
        id={FORM_ID}
        onSubmit={(e) => void handleSubmit(onSubmit)(e)}
        noValidate
        className="space-y-4"
      >
        <Field
          id="dates-start"
          label="Block start"
          error={errors.start?.message}
        >
          {(props) => (
            <input
              {...props}
              {...register("start")}
              type="date"
              className={inputClass}
            />
          )}
        </Field>
        <Field id="dates-race" label="Race date" error={errors.race?.message}>
          {(props) => (
            <input
              {...props}
              {...register("race")}
              type="date"
              className={inputClass}
            />
          )}
        </Field>
        <p aria-live="polite" className="min-h-6 text-slate-800">
          {length}
        </p>
      </form>
    </WizardLayout>
  );
}
