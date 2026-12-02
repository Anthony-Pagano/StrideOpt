import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { useNavigate } from "react-router";
import { useStrata } from "../../api/queries";
import type { Strata } from "../../api/types";
import { ErrorAlert } from "../../ui/ErrorAlert";
import { RetryAlert } from "../../ui/RetryAlert";
import { Field, inputClass } from "../Field";
import { athleteFormSchema, type AthleteForm } from "../schemas";
import { useWizard } from "../state";
import { WizardLayout } from "../WizardLayout";

const FORM_ID = "athlete-form";

const GENDER_LABELS: Record<string, string> = {
  male: "Male",
  female: "Female",
};

export function AthleteStep() {
  const { data } = useWizard();
  const navigate = useNavigate();
  const strata = useStrata(data.goal?.eventId);
  const onBack = () => {
    void navigate("/setup/hours");
  };
  if (strata.data === undefined) {
    return (
      <WizardLayout
        step="athlete"
        title="About you"
        formId={FORM_ID}
        onBack={onBack}
        nextDisabled
      >
        {strata.isError ? (
          <RetryAlert
            error={strata.error}
            onRetry={() => void strata.refetch()}
          />
        ) : (
          <p>Loading age groups…</p>
        )}
      </WizardLayout>
    );
  }
  return (
    <AthleteForm
      strata={strata.data}
      error={strata.isError ? strata.error : null}
    />
  );
}

function AthleteForm({ strata, error }: { strata: Strata; error: unknown }) {
  const { data, save } = useWizard();
  const navigate = useNavigate();
  const {
    register,
    handleSubmit,
    getValues,
    formState: { errors },
  } = useForm<AthleteForm>({
    resolver: zodResolver(athleteFormSchema),
    defaultValues: {
      gender: data.athlete?.gender,
      ageGroup: data.athlete?.ageGroup ?? "",
    },
  });

  const onSubmit = (values: AthleteForm) => {
    save("athlete", values);
    void navigate("/setup/benchmarks");
  };
  const onBack = () => {
    const parsed = athleteFormSchema.safeParse(getValues());
    if (parsed.success) save("athlete", parsed.data);
    void navigate("/setup/hours");
  };

  return (
    <WizardLayout
      step="athlete"
      title="About you"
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
        <Field
          id="athlete-gender"
          label="Gender"
          error={errors.gender?.message}
        >
          {(props) => (
            <select {...props} {...register("gender")} className={inputClass}>
              <option value="">Select</option>
              {strata.genders.map((g) => (
                <option key={g} value={g}>
                  {GENDER_LABELS[g] ?? g}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field
          id="athlete-age"
          label="Age group"
          error={errors.ageGroup?.message}
        >
          {(props) => (
            <select {...props} {...register("ageGroup")} className={inputClass}>
              <option value="">Select</option>
              {strata.age_groups.map((a) => (
                <option key={a} value={a}>
                  {a}
                </option>
              ))}
            </select>
          )}
        </Field>
      </form>
    </WizardLayout>
  );
}
