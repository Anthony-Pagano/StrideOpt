// The browser half of `scripts/check_live_stack.sh` (run that, not this): against a live-mode
// build served at SITE_URL and a real API, answers the questionnaire for RACE (`10k` or
// `marathon`) with a block of WEEKS weeks, waits for the plan, checks its header, splits and
// calendar, reloads it, downloads its CSV and checks the first line; then a second visitor (a
// fresh browser context) gives the same answers, which the API's run cache should answer.
// Prints each plan request's time and its `X-StrideOpt-Cache` header. Exits 1 on the first
// failed check. Run with plain `node` from web/ (Node 22+ strips types: erasable syntax only).
import { readFile } from "node:fs/promises";
import { chromium, type Browser, type Page, type Response } from "@playwright/test";

const SITE_URL = required("SITE_URL");
const RACE = process.env.RACE ?? "10k";
const WEEKS = Number(process.env.WEEKS ?? "6");
const BLOCK_START = "2027-01-04";
const CSV_HEADER = "date,sport,workout_name,duration_min,targets";
// A real plan: the API's run timeout is 240 s.
const PLAN_TIMEOUT_MS = 300_000;
const STEP_TIMEOUT_MS = 20_000;

type Answers = {
  raceName: string;
  goalTime: string;
  weeklyHours: string;
  tenKTime: string;
  runHours: string;
};

const ANSWERS: Record<string, Answers> = {
  "10k": {
    raceName: "10 km",
    goalTime: "0:48:00",
    weeklyHours: "6",
    tenKTime: "50:00",
    runHours: "3",
  },
  marathon: {
    raceName: "Marathon",
    goalTime: "3:45:00",
    weeklyHours: "8",
    tenKTime: "48:00",
    runHours: "4",
  },
};

function required(name: string): string {
  const value = process.env[name];
  if (value === undefined || value === "") throw new Error(`${name} is not set`);
  return value;
}

function addWeeks(isoDate: string, weeks: number): string {
  const d = new Date(`${isoDate}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + weeks * 7);
  return d.toISOString().slice(0, 10);
}

function check(ok: boolean, what: string): void {
  if (!ok) throw new Error(`check failed: ${what}`);
  console.log(`  ok: ${what}`);
}

async function answerQuestionnaire(page: Page, a: Answers): Promise<void> {
  const next = page.getByRole("button", { name: "Next" });
  await page.goto(SITE_URL);
  await page.getByRole("heading", { level: 1, name: "Your goal" }).waitFor();
  const race = page.getByLabel("Goal race");
  await race.locator(`option[value='${RACE}']`).waitFor({ state: "attached" });
  await race.selectOption(RACE);
  await page.getByLabel("Goal time").fill(a.goalTime);
  await next.click();

  await page.getByRole("heading", { name: "Training block" }).waitFor();
  await page.getByLabel("Block start").fill(BLOCK_START);
  await page.getByLabel("Race date").fill(addWeeks(BLOCK_START, WEEKS));
  await next.click();

  await page.getByRole("heading", { name: "Weekly hours" }).waitFor();
  await page.getByLabel("Weekly hours ceiling").fill(a.weeklyHours);
  await next.click();

  await page.getByRole("heading", { name: "About you" }).waitFor();
  const ageGroup = page.getByLabel("Age group");
  await ageGroup.locator("option[value='30-34']").waitFor({ state: "attached" });
  await page.getByLabel("Gender").selectOption("male");
  await ageGroup.selectOption("30-34");
  await next.click();

  await page.getByRole("heading", { name: "Benchmarks" }).waitFor();
  await page.getByRole("group", { name: "Run" }).getByLabel("10 km").check();
  await page.getByLabel("Run time").fill(a.tenKTime);
  await next.click();

  await page.getByRole("heading", { name: "Recent training" }).waitFor();
  await page.getByLabel("Run hours per week").fill(a.runHours);
  await next.click();
}

type Run = { seconds: number; cache: string; body: string };

/** Clicks "Generate plan" and times the `POST /api/plans/run` it sends, to its response. */
async function generate(page: Page): Promise<Run> {
  const isRun = (r: Response) =>
    r.request().method() === "POST" && r.url().endsWith("/api/plans/run");
  const responded = page.waitForResponse(isRun, { timeout: PLAN_TIMEOUT_MS });
  const started = performance.now();
  await page.getByRole("button", { name: "Generate plan" }).click();
  const response = await responded;
  const seconds = (performance.now() - started) / 1000;
  const headers = await response.allHeaders();
  if (response.status() !== 200) {
    const text = await response.text();
    throw new Error(`POST /api/plans/run answered ${String(response.status())}: ${text}`);
  }
  return {
    seconds,
    cache: headers["x-strideopt-cache"] ?? "(none)",
    body: response.request().postData() ?? "",
  };
}

async function checkPlan(page: Page, a: Answers): Promise<void> {
  await page
    .getByRole("heading", { level: 1, name: "Your plan", exact: true })
    .waitFor({ timeout: STEP_TIMEOUT_MS });
  const header = page.locator("header", { has: page.getByRole("heading", { level: 2 }) });
  const headline = (await header.getByRole("heading", { level: 2 }).textContent()) ?? "";
  check(headline.trim() !== "", `the plan's headline: "${headline.trim()}"`);
  await header.getByText(`Race: ${a.raceName}`).waitFor({ timeout: STEP_TIMEOUT_MS });
  check(true, `the header names the race (Race: ${a.raceName})`);
  check(
    (await page.getByText("Demo:", { exact: false }).count()) === 0,
    "no demo note: a live plan",
  );
  const runSplit = page.locator("dl dt", { hasText: /^Run$/ });
  check((await runSplit.count()) >= 1, "the predicted splits show a run split");
  const weeks = await page.getByText(/^Week \d+ · /).count();
  // The race day itself may open one more week.
  check(weeks >= WEEKS, `the calendar shows the block's weeks (${String(weeks)})`);
}

async function visitor(browser: Browser, a: Answers, full: boolean): Promise<Run> {
  const context = await browser.newContext({ acceptDownloads: true });
  try {
    const page = await context.newPage();
    let runRequests = 0;
    page.on("request", (r) => {
      if (r.method() === "POST" && r.url().endsWith("/api/plans/run")) runRequests += 1;
    });
    await answerQuestionnaire(page, a);
    const run = await generate(page);
    await checkPlan(page, a);
    const url = page.url();
    check(/\/plans\/[0-9a-f-]{36}$/.test(url), `the plan has its own address (${url})`);
    if (!full) return run;

    await page.reload();
    await page.getByText(`Race: ${a.raceName}`).waitFor({ timeout: STEP_TIMEOUT_MS });
    check(runRequests === 1, "a reload shows the plan again without planning again");

    const [download] = await Promise.all([
      page.waitForEvent("download", { timeout: STEP_TIMEOUT_MS }),
      page.getByRole("button", { name: "Download CSV" }).click(),
    ]);
    const path = await download.path();
    const firstLine = (await readFile(path, "utf-8")).split(/\r?\n/, 1)[0];
    check(firstLine === CSV_HEADER, `the CSV's first line is "${String(firstLine)}"`);
    return run;
  } finally {
    await context.close();
  }
}

async function main(): Promise<void> {
  const a = ANSWERS[RACE];
  if (a === undefined) throw new Error(`RACE must be one of ${Object.keys(ANSWERS).join(", ")}`);
  if (!Number.isInteger(WEEKS) || WEEKS < 1) {
    throw new Error("WEEKS must be a whole number of weeks");
  }
  const browser = await chromium.launch();
  try {
    console.log(`visitor 1: ${a.raceName}, ${String(WEEKS)}-week block`);
    const first = await visitor(browser, a, true);
    console.log("visitor 2: the same answers in a fresh browser");
    const second = await visitor(browser, a, false);
    check(second.body === first.body, "both visitors sent the same request body");
    console.log(
      `plan request 1: ${first.seconds.toFixed(3)} s, X-StrideOpt-Cache: ${first.cache}`,
    );
    console.log(
      `plan request 2: ${second.seconds.toFixed(3)} s, X-StrideOpt-Cache: ${second.cache}`,
    );
    check(first.cache === "miss" && second.cache === "hit", "the repeat came from the run cache");
  } finally {
    await browser.close();
  }
}

await main();
