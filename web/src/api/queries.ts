import {
  QueryClient,
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationResult,
  type UseQueryResult,
} from "@tanstack/react-query";
import { useCallback, useRef } from "react";
import { ApiError, apiFetch } from "./client";
import type { EventSummary, JobCreated, JobStatus, PlanRun, Profile, Strata } from "./types";

const POLL_MS = 1000;
const MAX_RETRIES = 2;
export const PLAN_NOT_FOUND = "This plan doesn't exist or has expired.";

export function createQueryClient(): QueryClient {
  return new QueryClient({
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
}

export function useEvents(): UseQueryResult<EventSummary[]> {
  return useQuery({
    queryKey: ["events"],
    queryFn: () => apiFetch<EventSummary[]>("/api/events"),
  });
}

/** Every event, generic races first (`?all=true`): for finding the race of any plan. */
export function useAllEvents(): UseQueryResult<EventSummary[]> {
  return useQuery({
    queryKey: ["events", "all"],
    queryFn: () => apiFetch<EventSummary[]>("/api/events?all=true"),
  });
}

export function useStrata(eventId: string | undefined): UseQueryResult<Strata> {
  return useQuery({
    queryKey: ["strata", eventId],
    queryFn: () => apiFetch<Strata>(`/api/events/${encodeURIComponent(eventId ?? "")}/strata`),
    enabled: eventId !== undefined && eventId !== "",
  });
}

/**
 * Creates a plan job. A job id can repeat (the mock derives it from the race's distance), so
 * any status cached under the new id belongs to an earlier job and is dropped.
 */
export function useCreatePlan(): UseMutationResult<JobCreated, Error, Profile> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (profile: Profile) =>
      apiFetch<JobCreated>("/api/plans", { method: "POST", body: JSON.stringify(profile) }),
    onSuccess: (job) => {
      queryClient.removeQueries({ queryKey: ["plan", job.job_id], exact: true });
    },
  });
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

/**
 * Plans inside one request (`POST /api/plans/run`, sync mode) and returns the finished plan.
 * `cancel` aborts the request in flight (the server may keep planning) and forgets it.
 */
export function useRunPlan(): UseMutationResult<PlanRun, Error, Profile> & { cancel: () => void } {
  const controller = useRef<AbortController | null>(null);
  const mutation = useMutation({
    mutationFn: (profile: Profile) => {
      const c = new AbortController();
      controller.current = c;
      return apiFetch<PlanRun>("/api/plans/run", {
        method: "POST",
        body: JSON.stringify(profile),
        signal: c.signal,
      });
    },
  });
  const { reset } = mutation;
  const cancel = useCallback(() => {
    controller.current?.abort();
    controller.current = null;
    reset();
  }, [reset]);
  return { ...mutation, cancel };
}
