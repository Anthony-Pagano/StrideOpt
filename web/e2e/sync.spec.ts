// Sync mode (VITE_API_MODE=sync) against the mock: one request plans, the browser keeps the plan.
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

async function expectNoSeriousViolations(page: Page, where: string) {
  const { violations } = await new AxeBuilder({ page }).analyze();
  const serious = violations.filter(
    (v) => v.impact === "serious" || v.impact === "critical",
  );
  expect(
    serious.map((v) => `${v.id} (${String(v.impact)}): ${v.help}`),
    `axe violations on ${where}`,
  ).toEqual([]);
}

async function answerQuestionnaire(page: Page) {
  const next = page.getByRole("button", { name: "Next" });
  await expect(page.getByRole("heading", { level: 1, name: "Your goal" })).toBeVisible();
  const race = page.getByLabel("Goal race");
  await expect(race.locator("option[value='ironman_70_3']")).toBeAttached();
  await race.selectOption("ironman_70_3");
  await page.getByLabel("Goal time").fill("7:00:00");
  await next.click();

  await expect(page.getByRole("heading", { name: "Training block" })).toBeVisible();
  await page.getByLabel("Block start").fill("2027-01-04");
  await page.getByLabel("Race date").fill("2027-04-25");
  await next.click();

  await expect(page.getByRole("heading", { name: "Weekly hours" })).toBeVisible();
  await page.getByLabel("Weekly hours ceiling").fill("10");
  await next.click();

  await expect(page.getByRole("heading", { name: "About you" })).toBeVisible();
  await expect(page.getByLabel("Age group").locator("option[value='30-34']")).toBeAttached();
  await page.getByLabel("Gender").selectOption("male");
  await page.getByLabel("Age group").selectOption("30-34");
  await next.click();

  await expect(page.getByRole("heading", { name: "Benchmarks" })).toBeVisible();
  await page.getByRole("group", { name: "Bike" }).getByLabel("FTP").check();
  await page.getByLabel("Power (watts)").fill("250");
  await page.getByRole("group", { name: "Run" }).getByLabel("5 km").check();
  await page.getByLabel("Run time").fill("21:00");
  await page.getByLabel("400 m time").fill("6:40");
  await page.getByLabel("200 m time").fill("3:10");
  await next.click();

  await expect(page.getByRole("heading", { name: "Recent training" })).toBeVisible();
  await page.getByLabel("Swim hours per week").fill("1.5");
  await page.getByLabel("Bike hours per week").fill("4");
  await page.getByLabel("Run hours per week").fill("3");
  await next.click();
}

test("sync flow: questionnaire → planning → plan → reload → CSV export", async ({ page }) => {
  const runRequests: string[] = [];
  page.on("request", (request) => {
    if (request.method() === "POST" && request.url().endsWith("/api/plans/run")) {
      runRequests.push(request.url());
    }
  });
  await page.goto("/");
  await answerQuestionnaire(page);

  // One request plans; the screen says so, with no percentage and no progress bar.
  await page.getByRole("button", { name: "Generate plan" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Building your plan" })).toBeVisible();
  await expect(
    page.getByText("Planning your block… this can take up to a minute."),
  ).toBeVisible();
  await expect(page.getByRole("progressbar")).toHaveCount(0);
  await expectNoSeriousViolations(page, "planning screen");

  // The plan, kept in this browser under a new id.
  await expect(page).toHaveURL(/\/plans\/[0-9a-f-]{36}$/);
  await expect(page.getByRole("heading", { level: 1, name: "Your plan", exact: true })).toBeVisible();
  const planHeader = page.locator("header", { has: page.getByRole("heading", { level: 2 }) });
  await expect(planHeader.getByText("Race: 70.3 triathlon")).toBeVisible();
  await expect(
    planHeader.getByText("Compared against a synthetic field of finishers, not real race results."),
  ).toBeVisible();
  expect(runRequests).toHaveLength(1);
  const planId = /\/plans\/([^/]+)$/.exec(page.url())?.[1] ?? "";
  await expectNoSeriousViolations(page, "plan view");

  // A reload shows the same plan from the browser's storage, without asking the API again.
  await page.reload();
  await expect(planHeader.getByText("Race: 70.3 triathlon")).toBeVisible();
  await expect(page.getByText("will not survive a reload")).toHaveCount(0);
  expect(runRequests).toHaveLength(1);

  // The CSV export posts the stored plan and downloads the file.
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Download CSV" }).click(),
  ]);
  expect(download.suggestedFilename()).toBe(`strideopt-plan-${planId}.csv`);
});

test("an unknown plan id says plans are kept only in the browser that made them", async ({
  page,
}) => {
  await page.goto("/plans/made-in-another-browser");
  await expect(page.getByRole("heading", { level: 1, name: "Plan not found" })).toBeVisible();
  await expect(
    page.getByText(
      "Plans are kept only in the browser that made them. Start over to make a new one.",
    ),
  ).toBeVisible();
});
