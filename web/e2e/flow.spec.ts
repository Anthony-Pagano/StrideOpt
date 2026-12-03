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

test("full flow: onboarding → plan → detail → exports", async ({ page }) => {
  await page.goto("/");

  // In mock mode every page says it is a demo; against the real API none does.
  const demoNotice = page.getByRole("complementary", { name: "Demo notice" });
  if (process.env.E2E_REAL === "1") await expect(demoNotice).toHaveCount(0);
  else await expect(demoNotice).toBeVisible();

  // Goal. Keyboard: pick the race, Tab to the goal time, type, Enter.
  await expect(page.getByRole("heading", { level: 1, name: "Your goal" })).toBeVisible();
  const race = page.getByLabel("Goal race");
  await expect(race.locator("option[value='ironman_70_3']")).toBeAttached();
  await race.selectOption("ironman_70_3");
  // The field behind the race is stated, and the fixture's field is synthetic.
  const field = page.getByText(
    "Compared against a synthetic field of finishers, not real race results.",
  );
  await expect(field).toBeVisible();
  const fieldId = await field.getAttribute("id");
  expect(fieldId).toBeTruthy();
  expect(await race.getAttribute("aria-describedby")).toContain(fieldId);
  await expectNoSeriousViolations(page, "goal step");
  await race.focus();
  await page.keyboard.press("Tab");
  await expect(page.getByLabel("Goal time")).toBeFocused();
  await page.keyboard.type("7:00:00");
  await page.keyboard.press("Enter");

  // Dates
  await expect(page.getByRole("heading", { name: "Training block" })).toBeVisible();
  await page.getByLabel("Block start").fill("2027-01-04");
  await page.getByLabel("Race date").fill("2027-04-25");
  await page.getByRole("button", { name: "Next" }).click();

  // Hours
  await expect(page.getByRole("heading", { name: "Weekly hours" })).toBeVisible();
  await page.getByLabel("Weekly hours ceiling").fill("10");
  await page.getByRole("button", { name: "Next" }).click();

  // About you
  await expect(page.getByRole("heading", { name: "About you" })).toBeVisible();
  await expect(page.getByLabel("Age group").locator("option[value='30-34']")).toBeAttached();
  await page.getByLabel("Gender").selectOption("male");
  await page.getByLabel("Age group").selectOption("30-34");
  await page.getByRole("button", { name: "Next" }).click();

  // Benchmarks
  await expect(page.getByRole("heading", { name: "Benchmarks" })).toBeVisible();
  await page.getByRole("group", { name: "Bike" }).getByLabel("FTP").check();
  await page.getByLabel("Power (watts)").fill("250");
  await page.getByRole("group", { name: "Run" }).getByLabel("5 km").check();
  await page.getByLabel("Run time").fill("21:00");
  await page.getByLabel("400 m time").fill("6:40");
  await page.getByLabel("200 m time").fill("3:10");
  await page.getByRole("button", { name: "Next" }).click();

  // Recent training
  await expect(page.getByRole("heading", { name: "Recent training" })).toBeVisible();
  await page.getByLabel("Swim hours per week").fill("1.5");
  await page.getByLabel("Bike hours per week").fill("4");
  await page.getByLabel("Run hours per week").fill("3");
  await page.getByRole("button", { name: "Next" }).click();

  // Review and generate
  await page.getByRole("button", { name: "Generate plan" }).click();
  await expect(page).toHaveURL(/\/plans\/[^/]+$/);

  // Generating screen, when caught.
  const building = page.getByRole("heading", { level: 1, name: "Building your plan" });
  // The mock job takes about 6 s, so the screen is always there; a real job may finish first.
  if (process.env.E2E_REAL !== "1" || (await building.isVisible())) {
    await expect(building).toBeVisible();
    await expect(
      page.getByRole("progressbar", { name: "Plan generation progress" }),
    ).toBeVisible();
    await expectNoSeriousViolations(page, "generating screen");
  }

  // Plan
  await expect(page.getByRole("heading", { level: 1, name: "Your plan", exact: true })).toBeVisible();
  await expect(
    page.getByRole("heading", { level: 2, name: /On track|No plan reaches/ }),
  ).toBeVisible();
  await expect(page.getByText("Predictions are approximate")).toBeVisible();
  if (process.env.E2E_REAL !== "1") await expect(demoNotice).toBeVisible();
  // The race and the field the plan was computed against, without opening anything.
  const planHeader = page.locator("header", { has: page.getByRole("heading", { level: 2 }) });
  await expect(planHeader.getByText("Race: 70.3 triathlon")).toBeVisible();
  // In mock mode the plan is the precomputed one for a sample athlete, and the page says so.
  if (process.env.E2E_REAL !== "1") {
    const demoNote = planHeader.getByText(/^Demo: the optimiser's plan for a sample athlete/);
    await expect(demoNote).toBeVisible();
    await expect(demoNote).toContainText(
      "Of your answers, only the race's distance is used.",
    );
    await expect(
      planHeader.getByText(/^Sample athlete: goal 5:30:00; bike FTP 250 W/),
    ).toBeVisible();
  }
  await expect(
    planHeader.getByText("Compared against a synthetic field of finishers, not real race results."),
  ).toBeVisible();
  await expect(page.getByText(/uses .* of 10 h/).first()).toBeVisible();
  const jobId = /\/plans\/([^/]+)$/.exec(page.url())?.[1] ?? "";
  expect(jobId).not.toBe("");
  await expectNoSeriousViolations(page, "plan view");
  await page.getByText("Model assumptions", { exact: true }).click();
  await expect(page.getByRole("region", { name: "Model assumptions table" })).toBeVisible();
  await expect(
    page.locator("details").getByText(
      "Compared against a synthetic field of finishers, not real race results.",
    ),
  ).toBeVisible();
  await expectNoSeriousViolations(page, "plan view with model assumptions open");

  // Workout detail
  const dayLink = page.locator("a[href*='/days/']").first();
  await dayLink.click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole("table")).toBeVisible();
  await expectNoSeriousViolations(page, "workout dialog");
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(page).toHaveURL(new RegExp(`/plans/${jobId}$`));
  await expect(dayLink).toBeFocused();

  // Exports
  for (const [name, ext] of [
    ["Download CSV", "csv"],
    ["Download calendar (.ics)", "ics"],
  ] as const) {
    const [download] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name }).click(),
    ]);
    expect(download.suggestedFilename()).toBe(`strideopt-plan-${jobId}.${ext}`);
  }

  // A plan link survives a reload (in mock mode too: the job id comes from the race's distance).
  if (process.env.E2E_REAL !== "1") expect(jobId).toBe("demo-ironman_70_3");
  await page.reload();
  await expect(planHeader.getByText("Race: 70.3 triathlon")).toBeVisible();

  // No horizontal scroll at phone width.
  if ((page.viewportSize()?.width ?? 1280) <= 375) {
    // A string expression: this tsconfig has no DOM types.
    const fits: unknown = await page.evaluate(
      "document.documentElement.scrollWidth <= document.documentElement.clientWidth",
    );
    expect(fits).toBe(true);
  }
});

test("a shared demo plan link opens that distance's plan in a fresh page", async ({ page }) => {
  test.skip(process.env.E2E_REAL === "1", "demo plan ids exist only in mock mode");
  await page.goto("/plans/demo-marathon");
  await expect(page.getByRole("heading", { level: 1, name: "Your plan", exact: true })).toBeVisible();
  const planHeader = page.locator("header", { has: page.getByRole("heading", { level: 2 }) });
  await expect(planHeader.getByText("Race: Marathon")).toBeVisible();
  await expect(
    planHeader.getByText("Sample athlete: goal 4:00:00; 10 km run in 50:00."),
  ).toBeVisible();
});
