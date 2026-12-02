import { useEvents } from "../../api/queries";
import { IN_SCOPE_SPORTS, useWizard, type InScopeSport } from "../state";

/** The sports (swim, bike, run) in the selected event, plus the events query state. */
export function useScope() {
  const events = useEvents();
  const { data } = useWizard();
  const event = events.data?.find((e) => e.id === data.goal?.eventId);
  const sports: InScopeSport[] = IN_SCOPE_SPORTS.filter((s) =>
    event?.sports.includes(s),
  );
  return { events, sports };
}
