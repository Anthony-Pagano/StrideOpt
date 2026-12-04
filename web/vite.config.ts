import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ command, mode }) => {
  const env = loadEnv(mode, process.cwd(), "VITE_");
  // A live build (sync mode, no mock) must know where its API is: without VITE_API_BASE_URL the
  // site would call localhost, and without a scheme the browser would read the address as a path
  // on the site itself.
  const live = env.VITE_API_MODE === "sync" && env.VITE_USE_MOCK !== "true";
  if (command === "build" && live) {
    const base = env.VITE_API_BASE_URL;
    if (!base) {
      throw new Error(
        "VITE_API_BASE_URL is not set. A live build (VITE_API_MODE=sync) needs the API's URL: " +
          "set VITE_API_BASE_URL (on Vercel, in the web project's environment variables).",
      );
    }
    if (!/^https?:\/\//.test(base)) {
      throw new Error(
        `VITE_API_BASE_URL must start with https:// (or http://), got ${JSON.stringify(base)}. ` +
          "Use the API's full address, for example https://<api-project>.vercel.app.",
      );
    }
  }
  return { plugins: [react(), tailwindcss()] };
});
