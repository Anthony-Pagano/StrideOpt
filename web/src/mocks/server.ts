import { setupServer } from "msw/node";
import { apiBaseUrl } from "../api/client";
import { createHandlers } from "./handlers";

/** The mock API for Vitest; `src/test/setup.ts` starts and stops it. */
export const mockServer = setupServer(...createHandlers({ baseUrl: apiBaseUrl() }));
