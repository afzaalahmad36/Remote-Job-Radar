// "My details" and copying from an application's page, in a real browser with a real clipboard.
// Signed in against the stub API; the profile and the application are answered here, with an
// invented person. Nothing leaves this machine.
import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

const WEB = "http://127.0.0.1:3001";
const STUB = "http://127.0.0.1:8765";
const SHOTS = process.env.PHONE_SHOTS; // a folder to put pictures in, for a person to look at
const APP = "9a4d4e6f-3f2b-4c1e-8b2a-1c5d7e9f0a3b";
const EMAIL = "a.rather.long.address.for.the.header@example.com";
const AT = "2026-12-01T09:30:00Z";
const application = {
  id: APP,
  status: "shortlisted",
  job: null,
  snapshot: {
    title: "Backend Engineer",
    company: "Example Co",
    apply_url: "https://jobs.example.com/apply",
    apply_email: null,
    source_name: "Example feed",
    post_url: null,
  },
  score: null,
  has_notes: false,
  has_draft: false,
  follow_up_on: null,
  created_at: AT,
  updated_at: AT,
  notes: null,
  email_draft: null,
  events: [{ from_status: null, to_status: "shortlisted", created_at: AT }],
};

async function signIn(page: Page): Promise<void> {
  let stored: Record<string, unknown> = {};
  await page.route("**/api/v1/profile", (route) => {
    if (route.request().method() === "PUT") {
      stored = { ...(route.request().postDataJSON() as object), updated_at: AT };
    }
    return route.fulfill({ json: stored });
  });
  await page.route(`**/api/v1/applications/${APP}`, (route) =>
    route.fulfill({ json: application }),
  );
  await page.request.post(`${STUB}/__reset`);
  await page.goto(`${WEB}/register`);
  await page.getByLabel("Email").fill(EMAIL);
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
  test(`details are saved once and copied from an application (${width}px wide)`, async ({
    page,
    context,
  }) => {
    await context.grantPermissions(["clipboard-read", "clipboard-write"], { origin: WEB });
    await page.setViewportSize({ width, height: 812 });
    await signIn(page);
    const clipboard = () => page.evaluate(() => navigator.clipboard.readText());

    await page.getByRole("link", { name: "My details" }).click();
    await page.getByRole("textbox", { name: "Full name" }).fill("Alex Example");
    await page.getByRole("textbox", { name: "Phone" }).fill("+44 20 7946 0000");
    await page.getByRole("textbox", { name: "Short introduction" }).fill("Hello.\n\nI build apps.");
    await page.getByRole("button", { name: "Add a project" }).click();
    const project = page.getByRole("group", { name: "Project 1" });
    await expect(project.getByLabel("Name")).toBeFocused();
    await page.keyboard.type("Job Radar");
    await project.getByLabel("Description").fill("Collects job posts and scores them.");
    await project.getByLabel("Skills").fill("Python, PostgreSQL");

    // Unsaved: a link inside the app asks first.
    let asked = "";
    page.once("dialog", (dialog) => {
      asked = dialog.message();
      void dialog.dismiss();
    });
    await page.getByRole("link", { name: "Jobs", exact: true }).click();
    expect(asked).toContain("not saved");
    await expect(page).toHaveURL(/\/details$/);

    await page.getByRole("button", { name: "Save details" }).click();
    await expect(page.getByText("Saved your details.")).toBeVisible();
    await expect(project.getByLabel("Skills")).toHaveValue("Python, PostgreSQL");
    await page.getByRole("button", { name: "Copy Full name" }).click();
    await expect(page.getByRole("button", { name: "Copied Full name" })).toBeVisible();
    expect(await clipboard()).toBe("Alex Example");
    await looksRight(page, `details-${width}`);

    await page.goto(`${WEB}/applications/${APP}`);
    await page.getByRole("button", { name: "Show your details" }).click();
    await page.getByRole("button", { name: "Copy Short introduction" }).click();
    await expect(page.getByRole("button", { name: "Copied Short introduction" })).toBeVisible();
    expect((await clipboard()).replaceAll("\r\n", "\n")).toBe("Hello.\n\nI build apps.");
    await looksRight(page, `application-details-${width}`);
  });
}
