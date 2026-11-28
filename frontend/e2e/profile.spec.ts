// The CV and preferences pages against the REAL stack. Needs the demo account seeded with
// --demo-password (CI does both); skipped without E2E_API_URL.
//
// Only the invented CV of tests/fixtures/cv is used. It leaves the demo account with empty
// preferences and no CV.
import { fileURLToPath } from "node:url";

import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

const API = process.env.E2E_API_URL;
const DEMO = { email: "demo@example.com", password: "demo-password-local-only" };
const CV = fileURLToPath(new URL("../../tests/fixtures/cv/alex_example.txt", import.meta.url));
const JOB = "Junior Python Developer"; // a demo post that lists Python

const open = (page: Page, name: string) =>
  page.getByRole("navigation", { name: "Main" }).getByRole("link", { name }).click();

/** The number of matches, once no scoring is pending. The page waits and reads itself again. */
async function matchCount(page: Page): Promise<number> {
  await expect(page.getByText(/^\d+ match(es)?$/)).toBeVisible({ timeout: 90_000 });
  await expect(page.getByText("Scores are updating")).toHaveCount(0, { timeout: 90_000 });
  const text = await page.getByText(/^\d+ match(es)?$/).textContent();
  return Number.parseInt(text!, 10);
}

async function noSeriousViolations(page: Page): Promise<void> {
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect(violations.filter((v) => v.impact === "serious" || v.impact === "critical")).toEqual([]);
}

test("a CV, skills and preferences can be managed, and the matches follow", async ({ page }) => {
  test.skip(!API, "E2E_API_URL is not set");
  test.setTimeout(240_000);
  const blocked: string[] = [];
  page.on("console", (message) => {
    if (message.text().includes("Content Security Policy")) blocked.push(message.text());
  });
  page.on("pageerror", (error) => blocked.push(error.message));

  await page.goto("/login");
  await page.getByLabel("Email").fill(DEMO.email);
  await page.getByLabel("Password").fill(DEMO.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Your matches" })).toBeVisible();
  await open(page, "CV");

  // Start without a CV (an earlier test may have left one).
  const upload = page.getByRole("button", { name: "Upload" });
  await expect(upload).toBeVisible();
  const remove = page.getByRole("button", { name: "Delete CV" });
  if (await remove.isVisible()) {
    await remove.click();
    await page.getByRole("button", { name: "Yes, delete it" }).click();
    await expect(page.getByText("were deleted")).toBeVisible();
  }
  const input = page.locator('input[type="file"]');

  // Almost 2 MB goes all the way to the API, whose own message comes back.
  await input.setInputFiles({
    name: "long.txt",
    mimeType: "text/plain",
    buffer: Buffer.alloc(2 * 1024 * 1024 - 1, "a"),
  });
  await upload.click();
  await expect(page.getByRole("alert").filter({ hasText: "too long" })).toBeVisible();
  // The web server's own limit, which the page's check normally keeps anyone from meeting.
  const status = await page.evaluate(async () => {
    const body = new Uint8Array(2 * 1024 * 1024 + 1);
    const headers = { "Content-Type": "text/plain" };
    return (await fetch("/api/v1/cv", { method: "PUT", headers, body })).status;
  });
  expect(status).toBe(413);

  await input.setInputFiles(CV);
  await upload.click();
  await expect(page.getByText("CV saved")).toBeVisible();
  await page.getByText("What we stored").click();
  const stored = page.locator("pre");
  await expect(stored).toContainText("Alex Example");
  await expect(stored).not.toContainText("alex.example@example.com");
  await expect(stored).not.toContainText("555 010 0199");
  const skills = page.getByRole("list", { name: "Your skills" });
  await expect(skills).toContainText("Python");
  await noSeriousViolations(page);

  // Without Python in the list, a Python job now says it is missing.
  await page.getByRole("button", { name: "Remove Python" }).click();
  await page.getByRole("button", { name: "Save skills" }).click();
  await expect(page.getByText("Skills saved")).toBeVisible();
  await open(page, "Matches");
  const before = await matchCount(page);
  const card = page.getByRole("article").filter({ has: page.getByRole("heading", { name: JOB }) });
  await expect(card.getByText("Python (missing)")).toBeVisible();

  // A salary no post reaches: jobs that state a lower maximum are now hidden.
  await open(page, "Preferences");
  await page.getByLabel("Amount").fill("900000000");
  await page.getByLabel("Currency").fill("usd");
  await page.getByLabel("Period").selectOption("year");
  await page.getByRole("button", { name: "Save preferences" }).click();
  await expect(page.getByText("Preferences saved")).toBeVisible();
  await expect(page.getByLabel("Currency")).toHaveValue("USD");
  await noSeriousViolations(page);
  await open(page, "Matches");
  await expect.poll(() => matchCount(page), { timeout: 90_000 }).toBeLessThan(before);

  // Put the preferences back and remove the CV.
  await open(page, "Preferences");
  await page.getByLabel("Amount").fill("");
  await page.getByLabel("Currency").fill("");
  await page.getByLabel("Period").selectOption("");
  await page.getByRole("button", { name: "Save preferences" }).click();
  await expect(page.getByText("Preferences saved")).toBeVisible();
  await open(page, "CV");
  await page.getByRole("button", { name: "Delete CV" }).click();
  await page.getByRole("button", { name: "Yes, delete it" }).click();
  await expect(page.getByText("were deleted")).toBeVisible();
  await open(page, "Matches");
  await expect(page.getByText("to see matches")).toBeVisible();

  expect(blocked).toEqual([]);
});
