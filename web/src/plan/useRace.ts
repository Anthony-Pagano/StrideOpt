import { useAllEvents } from "../api/queries";

/**
 * The race a plan was requested for, looked up among every event (a plan may be for a
 * specific race): its display name, or its id when the list failed or no longer has it, and
 * its event type, or null then; both null while loading. The field itself comes from the
 * plan's result, not from this list.
 */
export function useRace(eventId: string | undefined): {
  name: string | null;
  eventType: string | null;
} {
  const events = useAllEvents();
  if (eventId === undefined) return { name: null, eventType: null };
  if (events.data === undefined) return { name: events.isError ? eventId : null, eventType: null };
  const event = events.data.find((e) => e.id === eventId);
  return { name: event?.name ?? eventId, eventType: event?.event_type ?? null };
}
