// Confirming an address and resetting a password, in the PRODUCTION build against the stand-in API
// (e2e/stub-api.mjs) with email "set up". The links are the ones the emails would hold.
import AxeBuilder from "@axe-core/playwright";
import { type APIRequestContext, expect, type Page, test } from "@playwright/test";

const STUB_WEB = "http://127.0.0.1:3001";
const STUB_API = "http://127.0.0.1:8765";
const EMAIL = "links@example.com";
const PASSWORD = "long-enough-password";
const NEW_PASSWORD = "a-brand-new-passphrase";

test.use({ baseURL: STUB_WEB });
test.beforeEach(async ({ request }) => {
  await request.post(`${STUB_API}/__reset`);
  await request.post(`${STUB_API}/__email`);
});

const problem = (page: Page) => page.locator("p[role='alert']");

async function link(request: APIRequestContext, kind: "verify" | "reset"): Promise<string> {
  const links = (await (await request.get(`${STUB_API}/__links`)).json()) as Record<string, string>;
  return links[kind]!;
}

async function expectAccessible(page: Page): Promise<void> {
  const { violations } = await new AxeBuilder({ page }).analyze();
  const serious = violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(serious.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(" ")}`)).toEqual([]);
}

async function submitCredentials(page: Page, password: string, button: string): Promise<void> {
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: button }).click();
}

async function signUp(page: Page): Promise<void> {
  await page.goto("/register");
  await submitCredentials(page, PASSWORD, "Create account");
  await expect(page.getByRole("heading", { name: "Check your email" })).toBeVisible();
}

/** Open an emailed link, and check that the token left the address bar. */
async function open(page: Page, path: string, token: string): Promise<void> {
  await page.goto(`${path}#token=${token}`);
  await expect(page).toHaveURL(new RegExp(`${path}$`));
}

test("sign up, confirm the address, then sign in", async ({ page, context, request }) => {
  const sent: string[] = [];
  page.on("request", (r) => sent.push(`${r.url()} ${r.headers()["referer"] ?? ""}`));
  await signUp(page);
  expect(await context.cookies()).toEqual([]); // nobody is signed in yet
  await expectAccessible(page);
  await page.getByRole("button", { name: "Send it again" }).click();
  await expect(page.getByRole("status")).toContainText("new link");

  await page.goto("/login");
  await submitCredentials(page, PASSWORD, "Sign in");
  await expect(problem(page)).toContainText("Confirm your email first");
  await page.getByRole("button", { name: "Send it again" }).click();
  await expect(page.getByRole("status")).toContainText("new link");

  const token = await link(request, "verify");
  await open(page, "/verify", token);
  await expectAccessible(page);
  await page.getByRole("button", { name: "Confirm my email" }).click();
  await expect(page.getByRole("status")).toContainText("confirmed");
  await page.getByRole("link", { name: "Go to sign in" }).click();
  await submitCredentials(page, PASSWORD, "Sign in");
  await expect(page.getByText(EMAIL).first()).toBeVisible();
  expect(sent.join("\n")).not.toContain(token); // not in any URL or Referer

  await open(page, "/verify", token); // used once
  await page.getByRole("button", { name: "Confirm my email" }).click();
  await expect(problem(page)).toContainText("This link does not work");
});

test("forgot the password, choose a new one, sign in with it", async ({ page, request }) => {
  await signUp(page);
  await page.goto("/login");
  await page.getByRole("link", { name: "Forgot password?" }).click();
  await expect(page).toHaveURL(/\/forgot-password$/);
  await expectAccessible(page);
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByRole("button", { name: "Send the link" }).click();
  await expect(page.getByRole("status")).toContainText("If an account exists");

  const token = await link(request, "reset");
  await open(page, "/reset-password", token);
  await expectAccessible(page);
  await page.getByLabel("New password", { exact: true }).fill(NEW_PASSWORD);
  await page.getByLabel("New password again").fill(NEW_PASSWORD);
  await page.getByRole("button", { name: "Change password" }).click();

  await expect(page).toHaveURL(/\/login\?notice=password_reset$/);
  await expect(page.getByRole("status")).toContainText("Your password was changed");
  await submitCredentials(page, PASSWORD, "Sign in");
  await expect(problem(page)).toContainText("Wrong email or password.");
  await page.getByLabel("Password").fill(NEW_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText(EMAIL).first()).toBeVisible();
});

test("a link with a bad token offers a new one", async ({ page }) => {
  await open(page, "/reset-password", "reset-nope");
  await page.getByLabel("New password", { exact: true }).fill(NEW_PASSWORD);
  await page.getByLabel("New password again").fill(NEW_PASSWORD);
  await page.getByRole("button", { name: "Change password" }).click();

  await expect(problem(page)).toContainText("This link does not work");
  await expect(page.getByRole("link", { name: "Get a new link" })).toBeVisible();
});
