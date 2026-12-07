// Records the demo video behind docs/demo/demo.gif. Not a test and not part of the Playwright
// config (that one starts its own servers on fixed ports): run it by hand against a REAL stack
// whose database was filled with `scripts.seed_demo --demo-password`; docs/demo/README.md has
// the steps. It uses the browser's own video recording, so nothing but the page is captured.
//
// Only invented data: the demo account, the demo posts and the CV of tests/fixtures/cv. The CV is
// uploaded through the API before recording starts, and the CV page is never opened: the guard
// against committing a real CV (scripts/check_no_cv_files.py) stays as strict as it is.
import { mkdir, readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";

import { chromium } from "@playwright/test";

const WEB = process.env.DEMO_WEB_URL;
const API = process.env.DEMO_API_URL;
const OUT = process.env.DEMO_VIDEO_DIR;
if (!WEB || !API || !OUT) {
  throw new Error(
    "Set DEMO_WEB_URL, DEMO_API_URL and DEMO_VIDEO_DIR (see docs/demo/README.md).",
  );
}

const DEMO = {
  email: "demo@example.com",
  password: "demo-password-local-only",
};
const CV = fileURLToPath(
  new URL("../../tests/fixtures/cv/alex_example.txt", import.meta.url),
);
const SIZE = { width: 1000, height: 640 };
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function uploadInventedCv() {
  const login = await fetch(`${API}/api/v1/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(DEMO),
  });
  const { access_token: token } = await login.json();
  const upload = await fetch(`${API}/api/v1/cv`, {
    method: "PUT",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "text/plain" },
    body: await readFile(CV),
  });
  if (upload.status !== 200) throw new Error(`CV upload gave ${upload.status}`);
}

await mkdir(OUT, { recursive: true });
await uploadInventedCv();

const browser = await chromium.launch();
const context = await browser.newContext({
  baseURL: WEB,
  viewport: SIZE,
  colorScheme: "light",
  recordVideo: { dir: OUT, size: SIZE },
});
const page = await context.newPage();

// 1. Sign in (the password field shows dots).
await page.goto("/login");
await pause(1200);
await page.getByLabel("Email").pressSequentially(DEMO.email, { delay: 45 });
await page
  .getByLabel("Password")
  .pressSequentially(DEMO.password, { delay: 45 });
await pause(500);
await page.getByRole("button", { name: "Sign in" }).click();

// 2. The ranked matches, once the scores are in.
const cards = page.getByRole("article");
await cards.first().waitFor({ timeout: 90_000 });
await page
  .getByText("Scores are updating")
  .waitFor({ state: "detached", timeout: 90_000 });
await pause(3000);
await page.mouse.wheel(0, 260);
await pause(1500);
await page.mouse.wheel(0, -260);
await pause(800);

// 3. Why one job got its score.
const card = cards.filter({ hasText: "(missing)" }).first();
await card.getByRole("button", { name: "Why this score?" }).click();
await card.getByText("How the score was made").waitFor();
await card.scrollIntoViewIfNeeded();
await pause(4500);

// 4. The board of tracked applications.
await page
  .getByRole("navigation", { name: "Main" })
  .getByRole("link", { name: "Applications" })
  .click();
await page.getByRole("heading", { name: "Rejected (1)" }).waitFor();
await pause(2500);
await page.mouse.move(500, 300);
await page.mouse.wheel(700, 0); // the board is wider than the page: show the other columns
await pause(3000);

await context.close(); // writes the video file
await browser.close();
process.stdout.write(`Video written to ${OUT}\n`);
