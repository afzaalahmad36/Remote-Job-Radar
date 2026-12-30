// "Did you apply?" in a real browser: the apply link opens another tab, and the question waits on
// the card when the user comes back. Signed in against the stub API; the list, the tracking call
// and the employer's site are answered here, with invented data. Nothing leaves this machine.
import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

const WEB = "http://127.0.0.1:3001";
const STUB = "http://127.0.0.1:8765";
const SHOTS = process.env.PHONE_SHOTS; // a folder to put pictures in, for a person to look at
const JOB = "3f2b8c1e-9a4d-4e6f-8b2a-1c5d7e9f0a3b";
const APP = "9a4d4e6f-3f2b-4c1e-8b2a-1c5d7e9f0a3b";

const job = {
  id: JOB,
  source_id: JOB,
  external_id: "x",
  raw_text: "We are hiring.",
  posted_at: "2026-11-05T10:00:00Z",
  extraction_status: "extracted",
  created_at: "2026-11-05T10:00:00Z",
  title: "Backend Engineer",
  company: "Example Co",
  stack: ["Python"],
  seniority: "senior",
  salary_min: null,
  salary_max: null,
  salary_currency: null,
  remote_policy: "remote",
  apply_email: "jobs@example.com",
  apply_url: "https://jobs.example.com/apply",
  post_url: "https://news.example.com/item?id=1",
  application_id: null,
  application_status: null,
};

async function openJobs(page: Page): Promise<unknown[]> {
  const saved: unknown[] = [];
  await page.context().route("https://jobs.example.com/**", (route) =>
    route.fulfill({ contentType: "text/html", body: "<h1>The employer's form</h1>" }),
  );
  await page.route("**/api/v1/jobs?*", (route) =>
    route.fulfill({ json: { items: [job], total: 1, limit: 20, offset: 0 } }),
  );
  await page.route("**/api/v1/sources?*", (route) =>
    route.fulfill({ json: { items: [{ id: JOB, name: "Example feed" }], total: 1 } }),
  );
  await page.route("**/api/v1/applications", (route) => {
    saved.push(route.request().postDataJSON());
    return route.fulfill({ status: 201, json: { id: APP, status: "applied" } });
  });
  await page.request.post(`${STUB}/__reset`);
  await page.goto(`${WEB}/register`);
  await page.getByLabel("Email").fill("apply@example.com");
  await page.getByLabel("Password").fill("an-invented-password");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
  await page.goto(`${WEB}/jobs`);
  return saved;
}

for (const width of [1280, 375]) {
  test(`the question waits on the card, and Yes tracks the job (${width}px wide)`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 812 });
    const saved = await openJobs(page);
    const apply = page.getByRole("link", { name: "Apply on jobs.example.com" });

    const [employer] = await Promise.all([page.waitForEvent("popup"), apply.click()]);
    await expect(employer.getByRole("heading")).toHaveText("The employer's form");
    await employer.close();

    const question = page.getByRole("group", { name: "Did you apply? Backend Engineer" });
    await expect(question).toBeVisible();
    expect(saved).toEqual([]);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/did-you-apply-${width}.png` });
    const { violations } = await new AxeBuilder({ page }).analyze();
    expect(violations.filter((v) => v.impact === "serious" || v.impact === "critical")).toEqual([]);
    const sideways = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(sideways).toBe(0);

    // By keyboard: "Not yet" gives the focus back to the link that was opened.
    await question.getByRole("button", { name: "Not yet" }).press("Enter");
    await expect(question).toHaveCount(0);
    await expect(apply).toBeFocused();

    await Promise.all([page.waitForEvent("popup"), apply.press("Enter")]);
    await question.getByRole("button", { name: "Yes, I applied" }).click();
    await expect(page.getByRole("link", { name: /^Tracked: Applied/ })).toBeVisible();
    await expect(question).toHaveCount(0);
    expect(saved).toEqual([{ job_id: JOB, status: "applied" }]);
  });
}

for (const width of [1280, 375]) {
  test(`an unanswered question waits on the Applications page (${width}px wide)`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 812 });
    const saved = await openJobs(page);
    const counts = { shortlisted: 0, applied: 0, replied: 0, interview: 0, offer: 0, rejected: 0 };
    await page.route("**/api/v1/applications?*", (route) =>
      route.fulfill({ json: { items: [], total: 0, limit: 100, offset: 0, counts } }),
    );
    const list = page.getByRole("region", { name: /^Did you apply to these/ });
    const open = async () => {
      await page.goto(`${WEB}/jobs`);
      const apply = page.getByRole("link", { name: "Apply on jobs.example.com" });
      const [employer] = await Promise.all([page.waitForEvent("popup"), apply.click()]);
      await employer.close();
      await expect(page.getByRole("group", { name: /^Did you apply/ })).toBeVisible();
      await page.goto(`${WEB}/applications`); // a full page load: only the browser's list is left
    };

    await open();
    await expect(list).toContainText("Backend Engineer");
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/unanswered-${width}.png` });
    const { violations } = await new AxeBuilder({ page }).analyze();
    expect(violations.filter((v) => v.impact === "serious" || v.impact === "critical")).toEqual([]);
    const sideways = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(sideways).toBe(0);

    await list.getByRole("button", { name: "Not yet" }).click();
    await expect(list).toHaveCount(0);
    await page.reload();
    await expect(page.getByText("You are not tracking any job yet")).toBeVisible();
    await expect(list).toHaveCount(0);

    await open();
    await list.getByRole("button", { name: "Yes, I applied" }).click();
    await expect(list).toHaveCount(0);
    expect(saved).toEqual([{ job_id: JOB, status: "applied" }]);

    // Signing out leaves nothing behind.
    await open();
    await expect(list).toBeVisible();
    await page.getByRole("button", { name: "Sign out" }).click();
    await page.waitForURL("**/login");
    expect(await page.evaluate(() => localStorage.length)).toBe(0);
  });
}
