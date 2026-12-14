// The account page in the PRODUCTION build, against the stand-in API (e2e/stub-api.mjs): changing
// the password and deleting the account end the session for real, cookies included.
import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

const STUB_WEB = "http://127.0.0.1:3001";
const STUB_API = "http://127.0.0.1:8765";
const PASSWORD = "long-enough-password";
const NEW_PASSWORD = "a-brand-new-passphrase";
const EMAIL = "account@example.com";

test.use({ baseURL: STUB_WEB });
test.beforeEach(async ({ request }) => {
  await request.post(`${STUB_API}/__reset`);
});

/** The message of a failed form. Not `getByRole("alert")`: Next.js has a hidden one of its own. */
const problem = (page: Page) => page.locator("p[role='alert']");

async function signUp(page: Page): Promise<void> {
  await page.goto("/register");
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByText(EMAIL).first()).toBeVisible();
}

async function openAccount(page: Page): Promise<void> {
  await page.getByRole("link", { name: `Account: ${EMAIL}` }).click();
  await expect(page).toHaveURL(/\/account$/);
  await expect(page.getByRole("heading", { level: 1, name: "Account" })).toBeVisible();
}

async function fillPasswords(page: Page, current: string, next: string, again = next) {
  await page.getByLabel("Current password").fill(current);
  await page.getByLabel("New password", { exact: true }).fill(next);
  await page.getByLabel("New password again").fill(again);
}

test("the email in the header opens the account page, which has no serious violation", async ({
  page,
}) => {
  await signUp(page);

  await openAccount(page);
  await expect(page.getByRole("heading", { name: "Change password" })).toBeVisible();
  await page.getByRole("button", { name: "Delete my account…" }).click(); // check it open, too
  const { violations } = await new AxeBuilder({ page }).analyze();

  const serious = violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(serious.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(" ")}`)).toEqual([]);
});

test("changing the password signs out everywhere and the new one signs in", async ({
  page,
  context,
}) => {
  await signUp(page);
  await openAccount(page);
  await fillPasswords(page, PASSWORD, NEW_PASSWORD);

  await page.getByRole("button", { name: "Change password" }).click();

  await expect(page).toHaveURL(/\/login\?notice=password_changed$/);
  await expect(page.getByRole("status")).toContainText("Your password was changed");
  expect(await context.cookies()).toEqual([]); // both session cookies are gone
  await page.goto("/account");
  await expect(page).toHaveURL(/\/login/); // no session
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(problem(page)).toContainText("Wrong email or password.");
  await page.getByLabel("Password").fill(NEW_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText(EMAIL).first()).toBeVisible();
});

test("a wrong current password is said so and keeps the user signed in", async ({
  page,
  context,
}) => {
  await signUp(page);
  await openAccount(page);
  await fillPasswords(page, "not-my-password", NEW_PASSWORD);

  await page.getByRole("button", { name: "Change password" }).click();

  await expect(problem(page)).toHaveText("That password is not correct.");
  await expect(page).toHaveURL(/\/account$/); // not sent to sign-in: a 403 is not a lost session
  expect((await context.cookies()).map((c) => c.name).sort()).toEqual(["rjr_access", "rjr_refresh"]);
  await page.reload();
  await expect(page.getByRole("heading", { level: 1, name: "Account" })).toBeVisible();
});

test("two different new passwords are caught before anything is sent", async ({ page }) => {
  await signUp(page);
  await openAccount(page);
  await fillPasswords(page, PASSWORD, NEW_PASSWORD, "something-else-entirely");
  const sent: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("/api/account")) sent.push(request.url());
  });

  await page.getByRole("button", { name: "Change password" }).click();

  await expect(problem(page)).toHaveText("The two new passwords are not the same.");
  expect(sent).toEqual([]);
});

test("deleting the account needs the email and the password, then removes the account", async ({
  page,
  context,
}) => {
  await signUp(page);
  await openAccount(page);
  await page.getByRole("button", { name: "Delete my account…" }).click();
  const confirm = page.getByRole("button", { name: "Delete my account for good" });
  await expect(page.getByLabel(/Type your email address/)).toBeFocused();

  await expect(confirm).toBeDisabled();
  await page.getByLabel(/Type your email address/).fill(EMAIL);
  await page.getByLabel("Your password").fill("not-my-password");
  await confirm.click();
  await expect(problem(page)).toHaveText("That password is not correct.");
  await expect(page).toHaveURL(/\/account$/);

  await page.getByLabel("Your password").fill(PASSWORD);
  await confirm.click();

  await expect(page).toHaveURL(/\/login\?notice=account_deleted$/);
  await expect(page.getByRole("status")).toContainText("Your account and everything in it were deleted");
  expect(await context.cookies()).toEqual([]);
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(problem(page)).toContainText("Wrong email or password.");
});

test("another origin cannot delete or change anything", async ({ page, request }) => {
  await signUp(page);

  const forged = await page.request.delete("/api/account", {
    headers: { origin: "https://evil.example" },
    data: { password: PASSWORD },
  });
  const noOrigin = await request.post("/api/account/password", {
    data: { current_password: PASSWORD, new_password: NEW_PASSWORD },
  });

  expect(forged.status()).toBe(403);
  expect(noOrigin.status()).toBe(403);
  await page.reload();
  await expect(page.getByText(EMAIL).first()).toBeVisible(); // still signed in, account intact
});
