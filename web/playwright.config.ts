import { defineConfig } from "@playwright/test";

const real = process.env.E2E_REAL === "1";

export default defineConfig({
  testDir: "e2e",
  timeout: real ? 180_000 : 60_000,
  expect: { timeout: real ? 120_000 : 20_000 },
  reporter: "list",
  use: { baseURL: "http://localhost:5173" },
  projects: [
    { name: "desktop", use: { viewport: { width: 1280, height: 800 } } },
    { name: "mobile", use: { viewport: { width: 375, height: 812 } } },
  ],
  webServer: {
    command: "npm run dev -- --port 5173 --strictPort",
    url: "http://localhost:5173",
    reuseExistingServer: false,
    env: { VITE_USE_MOCK: real ? "false" : "true" },
  },
});
