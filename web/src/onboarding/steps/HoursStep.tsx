import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { useNavigate } from "react-router";
import { Field, inputClass } from "../Field";
import { hoursFormSchema, type HoursForm } from "../schemas";
import { useWizard } from "../state";
import { WizardLayout } from "../WizardLayout";

const FORM_ID = "hours-form";

export function HoursStep() {
  const { data, save } = useWizard();
  const navigate = useNavigate();
  const {
    register,
    handleSubmit,
    getValues,
    formState: { errors },
  } = useForm<HoursForm>({
    resolver: zodResolver(hoursFormSchema),
    // No default value when empty, so valueAsNumber reads NaN rather than 0.
    defaultValues: data.hours ? { ceiling: data.hours.ceiling } : {},
  });

  const onSubmit = (values: HoursForm) => {
    save("hours", values);
    void navigate("/setup/athlete");
  };
  const onBack = () => {
    const parsed = hoursFormSchema.safeParse(getValues());
    if (parsed.success) save("hours", parsed.data);
    void navigate("/setup/dates");
  };

  return (
    <WizardLayout
      step="hours"
      title="Weekly hours"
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
          id="hours-ceiling"
          label="Weekly hours ceiling"
          hint="This is a ceiling. Your plan may use less."
          error={errors.ceiling?.message}
        >
          {(props) => (
            <input
              {...props}
              {...register("ceiling", { valueAsNumber: true })}
              type="number"
              step={0.5}
              inputMode="decimal"
              className={inputClass}
            />
          )}
        </Field>
      </form>
    </WizardLayout>
  );
}
