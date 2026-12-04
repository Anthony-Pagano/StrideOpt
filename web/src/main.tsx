import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App.tsx";
import "./index.css";

async function bootstrap(): Promise<void> {
  // Read the variable here rather than through isMockMode(): the build replaces it with a
  // constant, so a build without the mock drops the mock and its precomputed plans.
  if (import.meta.env.VITE_USE_MOCK === "true") {
    const { startMockWorker } = await import("./mocks/browser.ts");
    await startMockWorker();
  }
  const root = document.getElementById("root");
  if (!root) throw new Error("Missing #root element");
  createRoot(root).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
}

void bootstrap();
