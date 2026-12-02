import type { QueryClient } from "@tanstack/react-query";
import { render, type RenderResult } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { AppRoutes } from "../app/routes";
import { AppProviders } from "../app/providers";
import { createQueryClient } from "../api/queries";
import type { WizardData } from "../onboarding/state";

export type AppRender = RenderResult & {
  queryClient: QueryClient;
  user: ReturnType<typeof userEvent.setup>;
};

export function renderApp(
  route: string,
  opts?: { wizard?: Partial<WizardData> },
): AppRender {
  const queryClient = createQueryClient();
  queryClient.setDefaultOptions({
    queries: { retry: false },
    mutations: { retry: false },
  });
  const user = userEvent.setup();
  const result = render(
    <AppProviders queryClient={queryClient} wizard={opts?.wizard}>
      <MemoryRouter initialEntries={[route]}>
        <AppRoutes />
      </MemoryRouter>
    </AppProviders>,
  );
  return { ...result, queryClient, user };
}
