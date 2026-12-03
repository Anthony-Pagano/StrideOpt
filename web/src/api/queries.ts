import {
  QueryClient,
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationResult,
  type UseQueryResult,
} from "@tanstack/react-query";
import { ApiError, apiFetch } from "./client";
import type { EventSummary, JobCreated, JobStatus, Profile, Strata } from "./types";

const POLL_MS = 1000;
const MAX_RETRIES = 2;
export const PLAN_NOT_FOUND = "This plan doesn't exist or has expired.";
const PLAN_EVENT = "plan-event";

export function createQueryClient(): QueryClient {
  const client = new QueryClient({
    defaultOptions: {
      queries: {
        retry: (failureCount, error) => {
          if (error instanceof ApiError && error.status !== null) {
            if (error.status >= 400 && error.status < 500) return false;
          }
          return failureCount < MAX_RETRIES;
        },
        refetchOnWindowFocus: false,
      },
    },
  });
  // Kept for the whole session, however long the plan takes to build (see usePlanEventId).
  client.setQueryDefaults([PLAN_EVENT], { gcTime: Infinity, staleTime: Infinity });
  return client;
}

export function useEvents(): UseQueryResult<EventSummary[]> {
  return useQuery({
    queryKey: ["events"],
    queryFn: () => apiFetch<EventSummary[]>("/api/events"),
  });
}

export function useStrata(eventId: string | undefined): UseQueryResult<Strata> {
  return useQuery({
    queryKey: ["strata", eventId],
    queryFn: () => apiFetch<Strata>(`/api/events/${encodeURIComponent(eventId ?? "")}/strata`),
    enabled: eventId !== undefined && eventId !== "",
  });
}

export function useCreatePlan(): UseMutationResult<JobCreated, Error, Profile> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (profile: Profile) =>
      apiFetch<JobCreated>("/api/plans", { method: "POST", body: JSON.stringify(profile) }),
    onSuccess: (job, profile) => {
      queryClient.setQueryData([PLAN_EVENT, job.job_id], profile.goal_event_id);
    },
  });
}

/**
 * The race a plan was requested for, or null when unknown. The API's plan status does
 * not say which race a plan is for, so the app remembers it for the plans it creates;
 * after a reload, or for a plan made elsewhere, it is unknown.
 */
export function usePlanEventId(jobId: string): string | null {
  const { data } = useQuery<string | null>({
    queryKey: [PLAN_EVENT, jobId],
    queryFn: () => null,
  });
  return data ?? null;
}

export function usePlanJob(jobId: string): UseQueryResult<JobStatus> {
  return useQuery({
    queryKey: ["plan", jobId],
    queryFn: () =>
      apiFetch<JobStatus>(`/api/plans/${encodeURIComponent(jobId)}`, {
        notFoundMessage: PLAN_NOT_FOUND,
      }),
    refetchInterval: (query) => {
      const error = query.state.error;
      if (error instanceof ApiError && error.status === 404) return false;
      const status = query.state.data?.status;
      if (status === "done" || status === "failed") return false;
      return POLL_MS;
    },
  });
}
