import { setupWorker } from "msw/browser";
import { apiBaseUrl } from "../api/client";
import { createHandlers } from "./handlers";

/** Starts the mock API in the browser (dev server with VITE_USE_MOCK=true). */
export async function startMockWorker(): Promise<void> {
  const worker = setupWorker(...createHandlers({ baseUrl: apiBaseUrl() }));
  // MSW 3 renamed `onUnhandledRequest` to `onUnhandledFrame`.
  await worker.start({ onUnhandledFrame: "bypass" });
}
