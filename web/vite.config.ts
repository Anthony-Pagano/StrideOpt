import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ command, mode }) => {
  const env = loadEnv(mode, process.cwd(), "VITE_");
  // A live build (sync mode, no mock) must know where its API is: without VITE_API_BASE_URL the
  // site would call localhost.
  const live = env.VITE_API_MODE === "sync" && env.VITE_USE_MOCK !== "true";
  if (command === "build" && live && !env.VITE_API_BASE_URL) {
    throw new Error(
      "VITE_API_BASE_URL is not set. A live build (VITE_API_MODE=sync) needs the API's URL: " +
        "set VITE_API_BASE_URL (on Vercel, in the web project's environment variables).",
    );
  }
  return { plugins: [react(), tailwindcss()] };
});
