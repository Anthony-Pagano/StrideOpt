import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { useNavigate } from "react-router";
import { useEvents } from "../../api/queries";
import type { EventSummary } from "../../api/types";
import { formatClock, parseClock } from "../../lib/format";
import { ErrorAlert } from "../../ui/ErrorAlert";
import { Field, inputClass } from "../Field";
import { goalFormSchema, type GoalForm } from "../schemas";
import { useWizard } from "../state";
import { WizardLayout } from "../WizardLayout";

const FORM_ID = "goal-form";

export function GoalStep() {
  const events = useEvents();
  if (events.isPending) {
    return (
      <WizardLayout step="goal" title="Your goal" formId={FORM_ID} nextDisabled>
        <p>Loading races…</p>
      </WizardLayout>
    );
  }
  if (events.isError) {
    return (
      <WizardLayout step="goal" title="Your goal" formId={FORM_ID} nextDisabled>
        <ErrorAlert error={events.error} />
      </WizardLayout>
    );
  }
  return <GoalForm_ events={events.data} />;
}

function GoalForm_({ events }: { events: EventSummary[] }) {
  const { data, save } = useWizard();
  const navigate = useNavigate();
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<GoalForm>({
    resolver: zodResolver(goalFormSchema),
    defaultValues: {
      eventId: data.goal?.eventId ?? "",
      goalTime: data.goal ? formatClock(data.goal.goalSeconds) : "",
    },
  });

  const onSubmit = (values: GoalForm) => {
    const goalSeconds = parseClock(values.goalTime);
    if (goalSeconds === null) return;
    save("goal", { eventId: values.eventId, goalSeconds });
    void navigate("/setup/dates");
  };

  return (
    <WizardLayout step="goal" title="Your goal" formId={FORM_ID}>
      <form
        id={FORM_ID}
        onSubmit={(e) => void handleSubmit(onSubmit)(e)}
        noValidate
        className="space-y-4"
      >
        <Field
          id="goal-event"
          label="Goal race"
          error={errors.eventId?.message}
        >
          {(props) => (
            <select {...props} {...register("eventId")} className={inputClass}>
              <option value="">Select a race</option>
              {events.map((e) => (
                <option key={e.id} value={e.id}>
                  {e.name}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field
          id="goal-time"
          label="Goal time"
          hint="h:mm:ss, e.g. 7:00:00"
          error={errors.goalTime?.message}
        >
          {(props) => (
            <input
              {...props}
              {...register("goalTime")}
              type="text"
              inputMode="numeric"
              autoComplete="off"
              className={inputClass}
            />
          )}
        </Field>
      </form>
    </WizardLayout>
  );
}
