// Takes the README's screenshot of the plan calendar: the demo's precomputed 70.3 plan,
// served by the mock API from a Vite dev server on a free port, at 1280 px wide, written to
// docs/images/plan-calendar.png at the repository root. It shows the plan's header and weeks
// FIRST_WEEK to LAST_WEEK of the calendar: the earlier weeks are replaced by one row saying
// they are not shown, and the image ends after LAST_WEEK. Run with plain `node` from web/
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
const FIRST_WEEK = 5;
const LAST_WEEK = 9;
// The image is clipped from the full page, so the viewport's height does not limit it.
const VIEWPORT = { width: 1280, height: 1000 };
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
    // Each calendar week is a <tbody> headed by a rowgroup <th>; weeks before FIRST_WEEK give way
    // to a single row that says so. A string expression: this tsconfig has no DOM types.
    await page.evaluate(`(() => {
      const weeks = [...document.querySelectorAll("tbody")].filter((b) =>
        b.querySelector("th[scope=rowgroup]"));
      const hidden = weeks.slice(0, ${String(FIRST_WEEK - 1)});
      const note = document.createElement("tbody");
      note.className = "border-t border-gray-300";
      note.innerHTML = '<tr><td colspan="7" class="p-1 text-sm italic text-gray-700">' +
        "Weeks 1–${String(FIRST_WEEK - 1)} not shown</td></tr>";
      hidden[0].before(note);
      for (const week of hidden) week.remove();
    })()`);
    const lastWeek = page.locator("tbody", {
      has: page.getByText(new RegExp(`^Week ${String(LAST_WEEK)} · `)),
    });
    const box = await lastWeek.boundingBox();
    if (box === null) throw new Error(`week ${String(LAST_WEEK)} is not on the page`);
    await mkdir(dirname(OUT), { recursive: true });
    await page.screenshot({
      path: OUT,
      fullPage: true,
      clip: { x: 0, y: 0, width: VIEWPORT.width, height: Math.ceil(box.y + box.height) },
      animations: "disabled",
      caret: "hide",
    });
    console.log(`wrote ${OUT}`);
  } finally {
    await browser.close();
    await server.close();
  }
}

await main();
