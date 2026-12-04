import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App.tsx";
import "./index.css";

async function bootstrap(): Promise<void> {
  // Mock mode (`VITE_USE_MOCK=true`, as `npm run dev` sets). Read inline wherever it is used: the
  // build replaces it with a constant, so a build without the mock (the live site) drops the
  // mock, its precomputed plans and every demo line.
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
