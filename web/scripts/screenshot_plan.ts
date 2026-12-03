// Takes the README's screenshot of the plan calendar: the demo's precomputed 70.3 plan,
// served by the mock API from a Vite dev server on a free port, at 1280 px wide, written to
// docs/images/plan-calendar.png at the repository root. Run with plain `node` from web/
// (`npm run screenshot`; Node 22+ strips types, so keep to erasable syntax). Repeatable: a
// fixed plan id, viewport, time zone, locale and colour scheme, and no animations; the output
// can still differ across machines through their fonts.
import { mkdir } from "node:fs/promises";
import { createServer as createNetServer } from "node:net";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";
import { createServer } from "vite";

const PLAN_ID = "demo-ironman_70_3";
// Tall enough for the header, the predicted splits and the first five weeks of the calendar.
const VIEWPORT = { width: 1280, height: 1216 };
const WEB_DIR = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const OUT = resolve(WEB_DIR, "..", "docs", "images", "plan-calendar.png");

function freePort(): Promise<number> {
  return new Promise((resolvePort, reject) => {
    const probe = createNetServer();
    probe.once("error", reject);
    probe.listen(0, "127.0.0.1", () => {
      const address = probe.address();
      const port = typeof address === "object" && address !== null ? address.port : 0;
      probe.close(() => {
        resolvePort(port);
      });
    });
  });
}

async function main(): Promise<void> {
  process.env.VITE_USE_MOCK = "true";
  const port = await freePort();
  const server = await createServer({
    root: WEB_DIR,
    logLevel: "warn",
    server: { host: "127.0.0.1", port, strictPort: true },
  });
  await server.listen();
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage({
      viewport: VIEWPORT,
      deviceScaleFactor: 1,
      colorScheme: "light",
      reducedMotion: "reduce",
      locale: "en-GB",
      timezoneId: "UTC",
    });
    await page.goto(`http://127.0.0.1:${String(port)}/plans/${PLAN_ID}`);
    await page.getByRole("heading", { level: 1, name: "Your plan", exact: true }).waitFor();
    await page.getByText("Race: 70.3 triathlon").waitFor();
    await page.evaluate("document.fonts.ready");
    // The heading takes focus on arrival; drop it so no focus ring shows.
    await page.evaluate("document.activeElement && document.activeElement.blur()");
    await mkdir(dirname(OUT), { recursive: true });
    await page.screenshot({ path: OUT, animations: "disabled", caret: "hide" });
    console.log(`wrote ${OUT}`);
  } finally {
    await browser.close();
    await server.close();
  }
}

await main();
