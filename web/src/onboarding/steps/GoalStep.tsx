import { zodResolver } from "@hookform/resolvers/zod";
import type { ReactNode } from "react";
import { useForm, useWatch } from "react-hook-form";
import { useNavigate } from "react-router";
import { useEvents } from "../../api/queries";
import type { EventSummary } from "../../api/types";
import { fieldSentence } from "../../lib/field";
import { formatClock, parseClock } from "../../lib/format";
import { ErrorAlert } from "../../ui/ErrorAlert";
import { RetryAlert } from "../../ui/RetryAlert";
import { Field, inputClass } from "../Field";
import { goalFormSchema, type GoalForm } from "../schemas";
import { STEP_TITLES, useWizard } from "../state";
import { WizardLayout } from "../WizardLayout";

const FORM_ID = "goal-form";
const TITLE = STEP_TITLES.goal;
const NO_RACES = "The StrideOpt API lists no races, so there is nothing to plan for yet.";

/** The races in the picker: generic ones (by distance) first, then specific ones. */
function raceGroups(events: EventSummary[]) {
  return [
    { label: "By distance", events: events.filter((e) => e.generic) },
    { label: "Specific races", events: events.filter((e) => !e.generic) },
  ].filter((g) => g.events.length > 0);
}

/** The step with no race to choose yet (loading, failed or empty): Next stays disabled. */
function NoForm({ children }: { children: ReactNode }) {
  return (
    <WizardLayout step="goal" title={TITLE} formId={FORM_ID} nextDisabled>
      {children}
    </WizardLayout>
  );
}

export function GoalStep() {
  const events = useEvents();
  if (events.data === undefined) {
    return (
      <NoForm>
        {events.isError ? (
          <RetryAlert
            error={events.error}
            onRetry={() => void events.refetch()}
          />
        ) : (
          <p>Loading races…</p>
        )}
      </NoForm>
    );
  }
  if (events.data.length === 0) {
    return (
      <NoForm>
        {events.isError ? <ErrorAlert error={events.error} /> : null}
        <p>{NO_RACES}</p>
      </NoForm>
    );
  }
  return (
    <GoalForm_
      events={events.data}
      error={events.isError ? events.error : null}
    />
  );
}

function GoalForm_({
  events,
  error,
}: {
  events: EventSummary[];
  error: unknown;
}) {
  const { data, save } = useWizard();
  const navigate = useNavigate();
  // A saved race the server no longer lists (an old id) starts the picker empty.
  const savedId = data.goal?.eventId;
  const {
    register,
    handleSubmit,
    control,
    formState: { errors },
  } = useForm<GoalForm>({
    resolver: zodResolver(goalFormSchema),
    defaultValues: {
      eventId: events.some((e) => e.id === savedId) ? savedId : "",
      goalTime: data.goal ? formatClock(data.goal.goalSeconds) : "",
    },
  });

  const chosenId = useWatch({ control, name: "eventId" });
  const chosen = events.find((e) => e.id === chosenId);
  const field = chosen ? fieldSentence(chosen) : null;

  const onSubmit = (values: GoalForm) => {
    const goalSeconds = parseClock(values.goalTime);
    if (goalSeconds === null) return;
    save("goal", { eventId: values.eventId, goalSeconds });
    void navigate("/setup/dates");
  };

  return (
    <WizardLayout step="goal" title={TITLE} formId={FORM_ID}>
      {error ? <ErrorAlert error={error} /> : null}
      <form
        id={FORM_ID}
        onSubmit={(e) => void handleSubmit(onSubmit)(e)}
        noValidate
        className="space-y-4"
      >
        <Field
          id="goal-event"
          label="Goal race"
          hint={field ?? undefined}
          error={errors.eventId?.message}
        >
          {(props) => (
            <select {...props} {...register("eventId")} className={inputClass}>
              <option value="">Select a race</option>
              {raceGroups(events).map((g) => (
                <optgroup key={g.label} label={g.label}>
                  {g.events.map((e) => (
                    <option key={e.id} value={e.id}>
                      {e.name}
                    </option>
                  ))}
                </optgroup>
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
              autoComplete="off"
              className={inputClass}
            />
          )}
        </Field>
      </form>
    </WizardLayout>
  );
}
