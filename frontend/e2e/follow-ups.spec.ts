// Reminders in a real browser: what is due stands above the board, and the date picker on an
// application's page. Signed in against the stub API; the applications are answered here, with
// invented jobs. Nothing leaves this machine.
import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

import { dayFromToday, dayText } from "../src/lib/follow-up";

const WEB = "http://127.0.0.1:3001";
const STUB = "http://127.0.0.1:8765";
const SHOTS = process.env.PHONE_SHOTS; // a folder to put pictures in, for a person to look at
const AT = "2026-12-01T09:30:00Z";
const IDS = ["9a4d4e6f-3f2b-4c1e-8b2a-1c5d7e9f0a3b", "3f2b8c1e-9a4d-4e6f-8b2a-1c5d7e9f0a3b"];

const application = (id: string, title: string, status: string, followUp: string | null) => ({
  id,
  status,
  follow_up_on: followUp,
  job: null,
  snapshot: {
    title,
    company: "Example Co",
    apply_url: "https://jobs.example.com/apply",
    apply_email: null,
    source_name: "Example feed",
    post_url: null,
  },
  score: null,
  has_notes: false,
  has_draft: false,
  created_at: AT,
  updated_at: AT,
  notes: null,
  email_draft: null,
  events: [{ from_status: null, to_status: status, created_at: AT }],
});

async function signIn(page: Page): Promise<void> {
  const stored = [
    application(IDS[0]!, "Backend Engineer", "applied", dayFromToday(-2)),
    application(IDS[1]!, "Senior Full Stack Developer", "interview", dayFromToday(5)),
  ];
  await page.route("**/api/v1/applications?*", (route) => {
    const dueBy = new URL(route.request().url()).searchParams.get("due_by");
    const items = stored.filter((a) => !dueBy || (a.follow_up_on && a.follow_up_on <= dueBy));
    const counts = { shortlisted: 0, applied: 1, replied: 0, interview: 1, offer: 0, rejected: 0 };
    return route.fulfill({ json: { items, total: items.length, limit: 100, offset: 0, counts } });
  });
  await page.route("**/api/v1/applications/*", (route) => {
    const found = stored.find((a) => route.request().url().endsWith(a.id))!;
    if (route.request().method() === "PATCH") {
      Object.assign(found, route.request().postDataJSON() as object);
    }
    return route.fulfill({ json: found });
  });
  await page.request.post(`${STUB}/__reset`);
  await page.goto(`${WEB}/register`);
  await page.getByLabel("Email").fill("reminders@example.com");
  await page.getByLabel("Password").fill("an-invented-password");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
}

async function looksRight(page: Page, picture: string): Promise<void> {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${picture}.png`, fullPage: true });
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect(violations.filter((v) => v.impact === "serious" || v.impact === "critical")).toEqual([]);
  const sideways = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(sideways).toBe(0);
}

for (const width of [1280, 375]) {
  test(`a due reminder is shown, put off and changed (${width}px wide)`, async ({ page }) => {
    await page.setViewportSize({ width, height: 812 });
    await signIn(page);
    const due = page.getByRole("region", { name: /^Time to follow up/ });

    await page.goto(`${WEB}/applications`);
    await expect(due).toContainText("Backend Engineer");
    await expect(due).not.toContainText("Full Stack"); // not yet
    await looksRight(page, `follow-ups-${width}`);

    await due.getByRole("button", { name: "Remind me in a week" }).click();
    await expect(due).toHaveCount(0);
    const card = page.getByRole("article", { name: "Backend Engineer" });
    await expect(card).toContainText(`Follow up on ${dayText(dayFromToday(7))}`);

    // Another day, from the application's page.
    await card.getByRole("link").click();
    const date = page.getByLabel("Follow up on");
    await expect(date).toHaveValue(dayFromToday(7));
    await date.fill(dayFromToday());
    await page.getByRole("button", { name: "Save date" }).click();
    await expect(page.getByText("Reminder saved.")).toBeVisible();
    await looksRight(page, `follow-up-date-${width}`);

    await page.goto(`${WEB}/applications`);
    await expect(due).toContainText("due today");
    await due.getByRole("button", { name: "Done" }).click();
    await expect(due).toHaveCount(0);
    await expect(card).not.toContainText("Follow");
  });
}
