import { setupWorker } from "msw/browser";
import { apiBaseUrl } from "../api/client";
import { createHandlers } from "./handlers";

// A sync-mode plan request answers after this long, so the planning screen can be seen.
const RUN_DELAY_MS = 3000;

/** Starts the mock API in the browser (dev server with VITE_USE_MOCK=true). */
export async function startMockWorker(): Promise<void> {
  const worker = setupWorker(
    ...createHandlers({ baseUrl: apiBaseUrl(), runDelayMs: RUN_DELAY_MS }),
  );
  // MSW 3 renamed `onUnhandledRequest` to `onUnhandledFrame`.
  await worker.start({ onUnhandledFrame: "bypass" });
}
