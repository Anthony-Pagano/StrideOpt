import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App.tsx";
import { isMockMode } from "./app/mockMode.ts";
import "./index.css";

async function bootstrap(): Promise<void> {
  if (isMockMode()) {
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
