// The Sources page with a company on it, on a wide screen and a phone. Signed in against the stub
// API; the sources are answered here, with invented data. Nothing leaves this machine.
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const WEB = "http://127.0.0.1:3001";
const STUB = "http://127.0.0.1:8765";
const SHOTS = process.env.PHONE_SHOTS; // a folder to put pictures in, for a person to look at

for (const width of [1280, 375]) {
  test(`a company is added and its words changed (${width}px wide)`, async ({ page }) => {
    await page.setViewportSize({ width, height: 812 });
    let stored: Record<string, unknown> | null = null;
    await page.route("**/api/v1/sources?*", (route) =>
      route.fulfill({ json: { items: [], total: 0, limit: 100, offset: 0 } }),
    );
    await page.route("**/api/v1/sources", (route) => {
      stored = {
        id: "3f2b8c1e-9a4d-4e6f-8b2a-1c5d7e9f0a3b",
        is_active: true,
        last_synced_at: null,
        last_error: null,
        ...route.request().postDataJSON(),
      };
      return route.fulfill({ status: 201, json: stored });
    });
    await page.route("**/api/v1/sources/*", (route) => {
      stored = { ...stored, ...route.request().postDataJSON() };
      return route.fulfill({ json: stored });
    });
    await page.request.post(`${STUB}/__reset`);
    await page.goto(`${WEB}/register`);
    await page.getByLabel("Email").fill("boards@example.com");
    await page.getByLabel("Password").fill("an-invented-password");
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
    await page.goto(`${WEB}/sources`);

    await page.getByLabel("Company name").fill("Example Co");
    await page.getByLabel("Jobs page address").fill("https://jobs.lever.co/example-co");
    await page.getByLabel("Words in the job title").fill("engineer, full stack");
    await page.getByLabel("Words in the location").fill("remote");
    await page.getByRole("button", { name: "Add company" }).press("Enter");

    const card = page.getByRole("article");
    await expect(card).toContainText("engineer, full stack");
    await card.getByRole("button", { name: "Change words" }).click();
    await card.getByLabel("Words in the location").fill("remote, Poland");
    if (SHOTS) {
      await page.screenshot({ path: `${SHOTS}/company-${width}.png`, fullPage: true });
    }
    const { violations } = await new AxeBuilder({ page }).analyze();
    expect(violations.filter((v) => v.impact === "serious" || v.impact === "critical")).toEqual([]);
    const sideways = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(sideways).toBe(0);

    await card.getByRole("button", { name: "Save words" }).press("Enter");
    await expect(card).toContainText("Words saved.");
    await expect(card).toContainText("remote, Poland");
    await expect(card.getByRole("button", { name: "Change words" })).toBeFocused();
    expect(stored).toMatchObject({
      config: {
        url: "https://jobs.lever.co/example-co",
        title_words: ["engineer", "full stack"],
        location_words: ["remote", "Poland"],
      },
    });
  });
}
