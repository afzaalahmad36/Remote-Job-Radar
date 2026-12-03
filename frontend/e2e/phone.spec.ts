// The applications board and one application on a phone-sized screen, against the REAL stack (demo
// account seeded with --demo-password); skipped without E2E_API_URL. It changes nothing.
//
// What a machine can check here: no sideways scrolling, stacked columns, controls large enough to
// tap, and axe. How it looks still needs a person.
import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

const API = process.env.E2E_API_URL;
const DEMO = { email: "demo@example.com", password: "demo-password-local-only" };
// WCAG 2.2, level AA, "Target Size (Minimum)": 24 by 24 CSS pixels.
const MIN_TARGET = 24;
const SHOTS = process.env.PHONE_SHOTS; // a folder to put pictures in, for a person to look at

test.use({ viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true });

/** Every visible control smaller than the minimum, as "name (width x height)". */
async function smallTargets(page: Page): Promise<string[]> {
  return page.locator("a[href], button, select, input, textarea").evaluateAll(
    (elements, minimum) =>
      elements.flatMap((element) => {
        const box = element.getBoundingClientRect();
        if (box.width <= 1 || box.height <= 1) return []; // not shown
        if (box.width >= minimum && box.height >= minimum) return [];
        const name = element.getAttribute("aria-label") || element.textContent || element.tagName;
        return [`${name.trim()} (${Math.round(box.width)} x ${Math.round(box.height)})`];
      }),
    MIN_TARGET,
  );
}

async function fitsThePhone(page: Page, picture: string): Promise<void> {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${picture}.png`, fullPage: true });
  const sideways = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect.soft(sideways, `${picture}: the page scrolls sideways`).toBe(0);
  expect.soft(await smallTargets(page), `${picture}: controls too small to tap`).toEqual([]);
  const { violations } = await new AxeBuilder({ page })
    .options({ rules: { "target-size": { enabled: true } } }) // off unless asked for
    .analyze();
  expect
    .soft(
      violations.filter((v) => v.impact === "serious" || v.impact === "critical").map((v) => v.id),
      `${picture}: accessibility`,
    )
    .toEqual([]);
}

test("the board and one application work on a phone", async ({ page }) => {
  test.skip(!API, "E2E_API_URL is not set");
  await page.goto("/login");
  await page.getByLabel("Email").fill(DEMO.email);
  await page.getByLabel("Password").fill(DEMO.password);
  await page.getByRole("button", { name: "Sign in" }).tap();
  await expect(page.getByRole("heading", { name: "Your matches" })).toBeVisible();

  await page
    .getByRole("navigation", { name: "Main" })
    .getByRole("link", { name: "Applications" })
    .tap();
  await expect(page.getByRole("heading", { name: "Rejected (1)" })).toBeVisible();
  // The columns stack: same left edge, one under the other.
  const columns = await page
    .getByRole("region")
    .evaluateAll((all) => all.map((c) => c.getBoundingClientRect()).map((b) => [b.x, b.y]));
  expect(columns).toHaveLength(6);
  expect(new Set(columns.map(([x]) => x)).size).toBe(1);
  expect(columns.map(([, y]) => y)).toEqual([...columns.map(([, y]) => y)].sort((a, b) => a! - b!));
  await fitsThePhone(page, "board");

  // One with notes and a draft, so every part of the page has something in it.
  await page
    .locator("article", { hasText: "Notes and Draft saved" })
    .first()
    .getByRole("link")
    .tap();
  await expect(page.getByRole("textbox", { name: "Email draft" })).toHaveValue(/^Subject: /);
  await fitsThePhone(page, "detail");

  // Both questions the page can ask, left unanswered with "keep".
  await page.getByRole("button", { name: "Stop tracking" }).tap();
  await page.getByRole("button", { name: "Write a draft" }).tap();
  await expect(page.getByRole("button", { name: "Keep my text" })).toBeVisible();
  await fitsThePhone(page, "detail-questions");
  await page.getByRole("button", { name: "Keep it" }).tap();
  await page.getByRole("button", { name: "Keep my text" }).tap();
});
