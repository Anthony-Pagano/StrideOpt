import { QueryClientProvider, type QueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { createQueryClient } from "../api/queries";

// Task 5 adds WizardProvider inside the query provider.
export function AppProviders({
  children,
  queryClient,
}: {
  children: ReactNode;
  queryClient?: QueryClient;
}) {
  const [fallback] = useState(() => createQueryClient());
  return <QueryClientProvider client={queryClient ?? fallback}>{children}</QueryClientProvider>;
}
