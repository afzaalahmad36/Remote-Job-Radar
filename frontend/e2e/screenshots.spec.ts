// Takes the web app's screenshots in docs/demo. Not a test of anything: it runs only when
// E2E_SCREENSHOTS is set, against a REAL stack with the demo account freshly seeded with
// --demo-password (docs/demo/README.md has the steps). Look at every picture before committing it.
//
// Only invented data: the demo posts and the CV of tests/fixtures/cv. The pictures show the page
// alone, so no address bar, tabs or profile. There is no picture of the CV page: the guard against
// committing a real CV (scripts/check_no_cv_files.py) rejects such files, and stays that way.
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";

import { expect, type Page, test } from "@playwright/test";

const API = process.env.E2E_API_URL;
const DEMO = { email: "demo@example.com", password: "demo-password-local-only" };
const CV = fileURLToPath(new URL("../../tests/fixtures/cv/alex_example.txt", import.meta.url));
const OUT = fileURLToPath(new URL("../../docs/demo/", import.meta.url));

test.use({ viewport: { width: 1100, height: 900 }, colorScheme: "light" });

const open = (page: Page, name: string) =>
  page.getByRole("navigation", { name: "Main" }).getByRole("link", { name }).click();

/** From the top of the page: the sticky top bar would otherwise hide what scrolled under it. */
async function shot(page: Page, name: string): Promise<void> {
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: `${OUT}${name}.png`, animations: "disabled" });
}

test("take the screenshots of docs/demo", async ({ page, request }) => {
  test.skip(!process.env.E2E_SCREENSHOTS || !API, "E2E_SCREENSHOTS and E2E_API_URL are not set");
  test.setTimeout(180_000);

  const login = await request.post(`${API}/api/v1/auth/login`, { data: DEMO });
  const { access_token: token } = (await login.json()) as { access_token: string };
  const upload = await request.put(`${API}/api/v1/cv`, {
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "text/plain" },
    data: await readFile(CV),
  });
  expect(upload.status()).toBe(200);

  await page.goto("/login");
  await page.getByLabel("Email").fill(DEMO.email);
  await page.getByLabel("Password").fill(DEMO.password);
  await page.getByRole("button", { name: "Sign in" }).click();

  // The top of the match list, as it is: nothing is picked to look good.
  const cards = page.getByRole("article");
  await expect(cards.first()).toBeVisible({ timeout: 90_000 });
  await expect(page.getByText("Scores are updating")).toHaveCount(0, { timeout: 90_000 });
  await shot(page, "06-web-matches");

  // The explanation of the best match that is missing something, so that it shows both sides.
  const card = cards.filter({ hasText: "(missing)" }).first();
  await card.getByRole("button", { name: "Why this score?" }).click();
  await expect(card.getByText("How the score was made")).toBeVisible();
  await card.screenshot({ path: `${OUT}07-web-explanation.png`, animations: "disabled" });

  // The board with the invented applications of the seed script: from 1280px all six columns fit.
  await page.setViewportSize({ width: 1440, height: 640 });
  await open(page, "Applications");
  await expect(page.getByRole("heading", { name: "Rejected (1)" })).toBeVisible();
  await shot(page, "09-web-board");

  await page.setViewportSize({ width: 1100, height: 600 });
  await open(page, "Sources");
  await expect(page.getByRole("heading", { name: "Demo feed (invented posts)" })).toBeVisible();
  await shot(page, "08-web-sources");
});
