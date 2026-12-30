// The jobs and sources pages against the REAL stack. Needs the demo account seeded with
// --demo-password (CI does both); skipped without E2E_API_URL.
//
// It adds a feed at example.com, pauses it and deletes it, and does the same with a company's page
// whose words it changes. The API looks that name up to check it
// is a public address; "Sync now" is never pressed, so no feed or company page is fetched.
import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

const API = process.env.E2E_API_URL;
const DEMO = { email: "demo@example.com", password: "demo-password-local-only" };
const FEED = "web-e2e feed";
const COMPANY = "web-e2e company";

const open = (page: Page, name: string) =>
  page.getByRole("navigation", { name: "Main" }).getByRole("link", { name }).click();

async function noSeriousViolations(page: Page): Promise<void> {
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect(violations.filter((v) => v.impact === "serious" || v.impact === "critical")).toEqual([]);
}

async function addFeed(page: Page, address: string): Promise<void> {
  await page.getByLabel("Name", { exact: true }).fill(FEED);
  await page.getByLabel("Feed address").fill(address);
  await page.getByRole("button", { name: "Add feed" }).click();
}

const cardOf = (page: Page, name: string) =>
  page.getByRole("article").filter({ has: page.getByRole("heading", { name, exact: true }) });

/** Delete every source with that name: a test's own, or one left by an interrupted run. */
async function removeAll(page: Page, name: string): Promise<void> {
  const card = cardOf(page, name);
  while ((await card.count()) > 0) {
    await card.first().getByRole("button", { name: "Delete" }).click();
    await page.getByRole("button", { name: "Yes, delete it" }).click();
    await expect(page.getByRole("button", { name: "Yes, delete it" })).toHaveCount(0);
  }
}

async function signIn(page: Page): Promise<void> {
  await page.goto("/login");
  await page.getByLabel("Email").fill(DEMO.email);
  await page.getByLabel("Password").fill(DEMO.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Your matches" })).toBeVisible();
}

test("jobs can be browsed and a feed added, paused and deleted", async ({ page }) => {
  test.skip(!API, "E2E_API_URL is not set");
  const blocked: string[] = [];
  page.on("console", (message) => {
    if (message.text().includes("Content Security Policy")) blocked.push(message.text());
  });
  page.on("pageerror", (error) => blocked.push(error.message));

  await signIn(page);

  // The 20 seeded posts, one page of them, each readable.
  await open(page, "Jobs");
  await expect(page.getByText("20 jobs")).toBeVisible();
  const first = page.getByRole("article").first();
  await first.getByRole("button", { name: "Read the post" }).click();
  await expect(first.getByRole("region", { name: "Post text" })).not.toBeEmpty();
  await noSeriousViolations(page);
  await page.getByLabel("Source").selectOption({ label: "Demo feed (invented posts)" });
  await page.getByRole("button", { name: "Apply" }).click();
  await expect(page).toHaveURL(/\/jobs\?source=[0-9a-f-]{36}$/);
  await expect(page.getByText("20 jobs")).toBeVisible();

  await open(page, "Sources");
  await expect(page.getByRole("heading", { name: "Demo feed (invented posts)" })).toBeVisible();
  const card = cardOf(page, FEED);
  await removeAll(page, FEED);

  // The API refuses an address on this machine; the page says so in its own words.
  await addFeed(page, "http://127.0.0.1:8000/api/v1/health");
  await expect(
    page.getByRole("alert").filter({ hasText: "public http or https" }),
  ).toBeVisible();
  await expect(card).toHaveCount(0);

  await addFeed(page, "https://example.com/web-e2e.rss");
  await expect(card).toContainText("Synced automatically");
  await expect(card).toContainText("Last synced: never");
  await card.getByRole("button", { name: "Pause" }).click();
  await expect(card).toContainText("Paused");
  await addFeed(page, "https://example.com/web-e2e.rss");
  await expect(page.getByRole("alert").filter({ hasText: "already have a feed" })).toBeVisible();
  await noSeriousViolations(page);

  await card.getByRole("button", { name: "Delete" }).click();
  await page.getByRole("button", { name: "Yes, delete it" }).click();
  await expect(card).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole("heading", { name: "Demo feed (invented posts)" })).toBeVisible();
  await expect(card).toHaveCount(0);

  expect(blocked).toEqual([]);
});

test("a company can be followed, its words changed, and removed", async ({ page }) => {
  test.skip(!API, "E2E_API_URL is not set");
  await signIn(page);
  await open(page, "Sources");
  await expect(page.getByRole("heading", { name: "Demo feed (invented posts)" })).toBeVisible();
  await removeAll(page, COMPANY);
  const card = cardOf(page, COMPANY);
  const add = async (address: string) => {
    await page.getByLabel("Company name").fill(COMPANY);
    await page.getByLabel("Jobs page address").fill(address);
    await page.getByRole("button", { name: "Add company" }).click();
  };

  // A company's own site is not one of the three; the page says what is.
  await add("https://example.com/careers");
  await expect(
    page.getByRole("alert").filter({ hasText: "Greenhouse, Lever or Ashby" }),
  ).toBeVisible();

  await page.getByLabel("Words in the job title").fill("engineer, full stack");
  await add("https://jobs.lever.co/web-e2e-invented/one-job"); // stored as the company's page
  await expect(card.getByText("https://jobs.lever.co/web-e2e-invented", { exact: true })).toBeVisible();
  await expect(card).toContainText("engineer, full stack");
  await add("https://jobs.lever.co/web-e2e-invented");
  await expect(page.getByRole("alert").filter({ hasText: "already follow" })).toBeVisible();

  await card.getByRole("button", { name: "Change words" }).click();
  await card.getByLabel("Words in the location").fill("remote, Poland");
  await card.getByRole("button", { name: "Save words" }).click();
  await expect(card).toContainText("Words saved.");
  await page.reload();
  await expect(card).toContainText("engineer, full stack");
  await expect(card).toContainText("remote, Poland");
  await noSeriousViolations(page);

  await removeAll(page, COMPANY);
  await expect(card).toHaveCount(0);
});
