import { QueryClientProvider, type QueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { createQueryClient } from "../api/queries";
import { WizardProvider, type WizardData } from "../onboarding/state";

export function AppProviders({
  children,
  queryClient,
  wizard,
}: {
  children: ReactNode;
  queryClient?: QueryClient;
  wizard?: Partial<WizardData>;
}) {
  const [fallback] = useState(() => createQueryClient());
  return (
    <QueryClientProvider client={queryClient ?? fallback}>
      <WizardProvider initial={wizard}>{children}</WizardProvider>
    </QueryClientProvider>
  );
}
