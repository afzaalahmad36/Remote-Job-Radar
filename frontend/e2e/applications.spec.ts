// Tracking a job from start to finish against the REAL stack: API, worker and database. Needs the
// demo account seeded with --demo-password (CI does both); skipped without E2E_API_URL.
//
// It tracks one demo job that is not tracked yet and stops tracking it at the end. Nothing is sent
// anywhere: the draft is text, and "Open in mail" is never pressed.
import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

const API = process.env.E2E_API_URL;
const DEMO = { email: "demo@example.com", password: "demo-password-local-only" };
const NOTE = "web-e2e note: follow up next week";

const open = (page: Page, name: string) =>
  page.getByRole("navigation", { name: "Main" }).getByRole("link", { name }).click();

async function noSeriousViolations(page: Page): Promise<void> {
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect(violations.filter((v) => v.impact === "serious" || v.impact === "critical")).toEqual([]);
}

test("a job can be tracked, moved, noted, drafted and dropped again", async ({ page }) => {
  test.skip(!API, "E2E_API_URL is not set");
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

  // Track the first job on the page that is not tracked yet.
  await open(page, "Jobs");
  // Wait for this page's list: the match list, still on screen while navigating, has buttons too.
  await expect(page.getByText("20 jobs")).toBeVisible();
  const button = page.getByRole("button", { name: /^Track / }).first();
  const title = (await button.getAttribute("aria-label"))!.slice("Track ".length);
  await button.click();
  await page.getByRole("link", { name: `Tracked: Shortlisted (${title})` }).click();
  await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
  await expect(page).toHaveURL(/\/applications\/[0-9a-f-]{36}$/);
  const address = new URL(page.url()).pathname;

  await page.getByLabel("Status").selectOption("applied");
  await expect(page.getByText(/Moved from Shortlisted to Applied/)).toBeVisible();
  await expect(page.getByLabel("Follow up on")).toHaveValue(/^\d{4}-\d{2}-\d{2}$/); // set by the API

  await page.getByRole("textbox", { name: "Notes" }).fill(NOTE);

  // Unsaved: a link inside the app and a reload both ask first.
  const asked: string[] = [];
  page.once("dialog", (dialog) => {
    asked.push(dialog.type());
    void dialog.dismiss(); // stay
  });
  await open(page, "Jobs");
  await expect(page.getByRole("textbox", { name: "Notes" })).toHaveValue(NOTE);
  expect(new URL(page.url()).pathname).toBe(address);
  page.once("dialog", (dialog) => {
    asked.push(dialog.type());
    void dialog.accept(); // reload anyway: the unsaved text is lost
  });
  await page.reload();
  await expect(page.getByRole("textbox", { name: "Notes" })).toHaveValue("");
  expect(asked).toEqual(["confirm", "beforeunload"]);

  await page.getByRole("textbox", { name: "Notes" }).fill(NOTE);
  await page.getByRole("button", { name: "Save notes" }).click();
  await expect(page.getByText("Saved your notes.")).toBeVisible();

  await page.getByRole("button", { name: "Write a draft" }).click();
  const draft = page.getByRole("textbox", { name: "Email draft" });
  await expect(draft).toHaveValue(/^Subject: [\s\S]*\[Your name\]$/);
  await draft.fill((await draft.inputValue()).replace("[Your name]", "Alex Example"));
  await page.getByRole("button", { name: "Save draft" }).click();
  await expect(page.getByText("Saved your draft.")).toBeVisible();
  await noSeriousViolations(page);

  // All of it was really stored.
  await page.reload();
  await expect(page.getByRole("textbox", { name: "Notes" })).toHaveValue(NOTE);
  await expect(draft).toHaveValue(/Alex Example$/);

  // On the board: in its column, and movable from there.
  await open(page, "Applications");
  const card = page.locator("article", { has: page.locator(`a[href="${address}"]`) });
  const column = (name: RegExp) => page.getByRole("region", { name });
  await expect(column(/^Applied/).locator(`a[href="${address}"]`)).toBeVisible();
  await expect(card).toContainText("Notes and Draft saved");
  await expect(card).toContainText("Follow up on");
  await noSeriousViolations(page);
  await card.getByRole("combobox").selectOption("interview");
  await expect(column(/^Interview/).locator(`a[href="${address}"]`)).toBeVisible();

  // Stop tracking: the card goes, and the job can be tracked again.
  await card.getByRole("link").click();
  await page.getByRole("button", { name: "Stop tracking" }).click();
  await page.getByRole("button", { name: "Yes, delete them" }).click();
  await expect(page).toHaveURL(/\/applications$/);
  await expect(page.locator(`a[href="${address}"]`)).toHaveCount(0);
  await open(page, "Jobs");
  await expect(page.getByRole("button", { name: `Track ${title}` }).first()).toBeVisible();

  expect(blocked).toEqual([]);
});
