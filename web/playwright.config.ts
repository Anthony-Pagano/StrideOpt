import { defineConfig } from "@playwright/test";

const real = process.env.E2E_REAL === "1";
// Sync mode (VITE_API_MODE=sync) against the mock is built and served on its own port (Vite
// allows one dev server per project).
const SYNC_PORT = 5174;
const SYNC_OUT = "dist-e2e-sync";
const SYNC_SPEC = /sync\.spec\.ts$/;

export default defineConfig({
  testDir: "e2e",
  timeout: real ? 180_000 : 60_000,
  expect: { timeout: real ? 120_000 : 20_000 },
  reporter: "list",
  use: { baseURL: "http://localhost:5173" },
  projects: [
    {
      name: "desktop",
      testIgnore: SYNC_SPEC,
      use: { viewport: { width: 1280, height: 800 } },
    },
    { name: "mobile", testIgnore: SYNC_SPEC, use: { viewport: { width: 375, height: 812 } } },
    ...(real
      ? []
      : [
          {
            name: "sync",
            testMatch: SYNC_SPEC,
            use: {
              baseURL: `http://localhost:${String(SYNC_PORT)}`,
              viewport: { width: 1280, height: 800 },
            },
          },
        ]),
  ],
  webServer: [
    {
      command: "npm run dev -- --port 5173 --strictPort",
      url: "http://localhost:5173",
      reuseExistingServer: false,
      env: { VITE_USE_MOCK: real ? "false" : "true" },
    },
    ...(real
      ? []
      : [
          {
            command:
              `npx vite build --outDir ${SYNC_OUT} --emptyOutDir --logLevel error && ` +
              `npx vite preview --outDir ${SYNC_OUT} --port ${String(SYNC_PORT)} --strictPort`,
            url: `http://localhost:${String(SYNC_PORT)}`,
            reuseExistingServer: false,
            env: { VITE_USE_MOCK: "true", VITE_API_MODE: "sync" },
          },
        ]),
  ],
});
