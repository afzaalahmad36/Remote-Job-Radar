// The remembered question, from the click on a card to the answer above the board. Invented jobs.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { applyClicks, clearApplyClicks, rememberApplyClick } from "@/lib/apply-clicks";
import type { ApplicationStatus } from "@/lib/applications";

import { ApplicationsBoard } from "./applications-board";
import { JobActions } from "./job-actions";

const router = { replace: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const JOB = "3f2b8c1e-9a4d-4e6f-8b2a-1c5d7e9f0a3b";
const APP = "9a4d4e6f-3f2b-4c1e-8b2a-1c5d7e9f0a3b";
const TITLE = "Backend Engineer";
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });

let tracked: { status: ApplicationStatus; job: boolean } | null;
let saveAnswer: () => Response;
const saved: string[] = [];

const application = () => ({
  id: APP,
  status: tracked!.status,
  score: null,
  follow_up_on: null,
  has_notes: false,
  has_draft: false,
  created_at: "2026-12-01T09:30:00Z",
  updated_at: "2026-12-01T09:30:00Z",
  job: tracked!.job ? { id: JOB, title: TITLE, company: null, stack: [] } : null,
  snapshot: { title: TITLE, company: null, source_name: "Invented feed" },
});

/** A small API: the board, the reminders (none) and the calls that save an answer. */
const api: typeof fetch = async (url, init) => {
  const path = String(url);
  const method = init?.method ?? "GET";
  if (method !== "GET") {
    saved.push(`${method} ${path} ${String(init?.body)}`);
    const answer = saveAnswer();
    if (answer.ok) tracked = { status: "applied", job: tracked?.job ?? true };
    return answer;
  }
  if (!path.includes("?")) return json(200, application());
  const items = tracked && !path.includes("due_by=") ? [application()] : [];
  const counts = { shortlisted: 0, applied: 0, replied: 0, interview: 0, offer: 0, rejected: 0 };
  return json(200, { items, total: items.length, limit: 100, offset: 0, counts });
};

const list = () => screen.queryByRole("region", { name: /^Did you apply to these/ });
const press = (name: string) =>
  fireEvent.click(within(list()!).getByRole("button", { name }));
const ready = () => screen.findByText(/You are not tracking any job yet|^Shortlisted \(/);

async function openBoard() {
  render(<ApplicationsBoard />);
  await ready();
}
const remember = (kind: "job" | "application" = "job") =>
  rememberApplyClick({ kind, id: kind === "job" ? JOB : APP, title: TITLE });

beforeEach(() => {
  clearApplyClicks();
  tracked = null;
  saved.length = 0;
  saveAnswer = () => json(200, { id: APP, status: "applied" });
  router.replace.mockReset();
  vi.stubGlobal("fetch", api);
});
afterEach(cleanup);

describe("on the card", () => {
  const openLink = (status: ApplicationStatus | null = null) => {
    const job = { id: JOB, apply_url: "https://example.com/a", apply_email: null, post_url: null };
    render(<JobActions job={job} title={TITLE} applicationId={status && APP} status={status} />);
    fireEvent.click(screen.getByRole("link", { name: "Apply on example.com" }));
  };

  it.each([null, "shortlisted"] as const)("an opened link is remembered (%s)", (status) => {
    openLink(status);

    expect(applyClicks()).toMatchObject([{ kind: "job", id: JOB, title: TITLE }]);
  });

  it("nothing is remembered for a job already applied to", () => {
    openLink("applied");

    expect(applyClicks()).toEqual([]);
  });

  it("Not yet is an answer", () => {
    openLink();
    fireEvent.click(screen.getByRole("button", { name: "Not yet" }));

    expect(applyClicks()).toEqual([]);
  });

  it("Yes is an answer once it was saved, not when saving failed", async () => {
    saveAnswer = () => json(502, { code: "api_unavailable" });
    openLink();
    fireEvent.click(screen.getByRole("button", { name: "Yes, I applied" }));
    await screen.findByRole("alert");
    expect(applyClicks()).toHaveLength(1);

    saveAnswer = () => json(201, { id: APP, status: "applied" });
    fireEvent.click(screen.getByRole("button", { name: "Yes, I applied" }));
    await screen.findByRole("link", { name: /^Tracked: Applied/ });
    expect(applyClicks()).toEqual([]);
  });
});

describe("above the board", () => {
  it("shows nothing when every question was answered", async () => {
    await openBoard();

    expect(list()).toBeNull();
  });

  it("asks also when no job is tracked yet, and Yes starts tracking it", async () => {
    remember();
    await openBoard();
    expect(list()!.textContent).toContain(TITLE);

    press("Yes, I applied");

    await screen.findByRole("article", { name: TITLE });
    expect(list()).toBeNull();
    expect(saved).toEqual([
      `POST /api/v1/applications ${JSON.stringify({ job_id: JOB, status: "applied" })}`,
    ]);
    expect(applyClicks()).toEqual([]);
  });

  it.each([
    ["job", true],
    ["application", false], // its post was deleted
  ] as const)("Yes moves a shortlisted %s", async (kind, job) => {
    tracked = { status: "shortlisted", job };
    remember(kind);
    await openBoard();

    press("Yes, I applied");

    await waitFor(() => expect(list()).toBeNull());
    expect(saved).toEqual([`PATCH /api/v1/applications/${APP} {"status":"applied"}`]);
  });

  it("Not yet removes only that job and saves nothing", async () => {
    rememberApplyClick({ kind: "job", id: APP, title: "Data Engineer" });
    remember();
    await openBoard();
    const row = screen.getByRole("group", { name: `Did you apply? ${TITLE}` });

    fireEvent.click(within(row).getByRole("button", { name: "Not yet" }));

    expect(list()!.textContent).toContain("Data Engineer");
    expect(list()!.textContent).not.toContain(TITLE);
    expect(document.activeElement).toBe(within(list()!).getByRole("heading"));
    expect(saved).toEqual([]);
  });

  it("forgets a job that was moved on by hand", async () => {
    tracked = { status: "interview", job: true };
    remember();
    await openBoard();

    expect(list()).toBeNull();
    expect(applyClicks()).toEqual([]);
  });

  it.each([
    [404, "not_found", "This job is no longer there."],
    [409, "conflict", "You already track this job."],
  ])("explains a %i and does not ask again", async (status, code, text) => {
    remember();
    saveAnswer = () => json(status, { code });
    await openBoard();

    press("Yes, I applied");

    await waitFor(() => expect(list()!.textContent).toContain(text));
    expect(applyClicks()).toEqual([]);
  });
});
