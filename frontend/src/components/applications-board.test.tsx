// All jobs here are invented.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Application, ApplicationPage, ApplicationStatus } from "@/lib/applications";

import { dayFromToday, dayText } from "@/lib/follow-up";

import { ApplicationsBoard } from "./applications-board";

const router = { replace: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const fetchMock = vi.fn<typeof fetch>();
const dueMock = vi.fn<typeof fetch>(); // the reminders' own request, so the order cannot matter
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
const ID = "3f2b8c1e-9a4d-4e6f-8b2a-1c5d7e9f0a3b";
const OTHER = "9a4d4e6f-3f2b-4c1e-8b2a-1c5d7e9f0a3b";

function card(
  title: string | null,
  status: ApplicationStatus,
  changes: Partial<Application> = {},
): Application {
  return {
    id: ID,
    status,
    score: 72,
    snapshot: {
      title,
      company: "Acme Corp",
      apply_url: null,
      post_url: null,
      apply_email: null,
      source_name: "Invented feed",
    },
    has_notes: false,
    has_draft: false,
    follow_up_on: null,
    created_at: "2026-12-01T09:30:00Z",
    updated_at: "2026-12-01T09:30:00Z",
    job: {
      id: OTHER,
      source_id: OTHER,
      title,
      company: "Acme Corp",
      stack: [],
      seniority: null,
      remote_policy: null,
      salary_min: null,
      salary_max: null,
      salary_currency: null,
      salary_period: null,
      posted_at: null,
      apply_email: null,
      apply_url: null,
      post_url: null,
    },
    ...changes,
  };
}

function board(items: Application[], total = items.length) {
  const counts = {
    shortlisted: 0,
    applied: 0,
    replied: 0,
    interview: 0,
    offer: 0,
    rejected: 0,
  };
  for (const item of items) counts[item.status] += 1;
  const page: ApplicationPage = { items, total, limit: 100, offset: 0, counts };
  return json(200, page);
}

const calls = () => fetchMock.mock.calls.map(([url, init]) => `${init?.method ?? "GET"} ${url}`);
const column = (name: RegExp) => within(screen.getByRole("region", { name }));
const move = (title: string, status: string) =>
  fireEvent.change(screen.getByRole("combobox", { name: `Move ${title} to` }), {
    target: { value: status },
  });

async function open(...items: Application[]) {
  fetchMock.mockResolvedValueOnce(board(items));
  render(<ApplicationsBoard />);
  await screen.findByRole("region", { name: /^Shortlisted/ });
}

beforeEach(() => {
  router.replace.mockReset();
  fetchMock.mockReset();
  dueMock.mockReset();
  dueMock.mockImplementation(() => Promise.resolve(board([])));
  const either: typeof fetch = (url, init) =>
    String(url).includes("due_by=") ? dueMock(url, init) : fetchMock(url, init);
  vi.stubGlobal("fetch", either);
});
afterEach(cleanup);

describe("the board", () => {
  it("asks for the whole board in one request", async () => {
    await open(card("Backend Engineer", "applied"));

    expect(calls()).toEqual(["GET /api/v1/applications?limit=100"]);
  });

  it("has a column for every status, in order, with the API's counts", async () => {
    await open(card("Backend Engineer", "applied"));

    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual([
      "Shortlisted (0)",
      "Applied (1)",
      "Replied (0)",
      "Interview (0)",
      "Offer (0)",
      "Rejected (0)",
    ]);
    expect(column(/^Applied/).getByRole("heading", { name: "Backend Engineer" })).toBeDefined();
    expect(column(/^Offer/).getByText("Nothing here.")).toBeDefined();
  });

  it("shows on a card the company, the score and what is saved", async () => {
    await open(card("Backend Engineer", "applied", { has_notes: true, has_draft: true }));

    expect(screen.getByText("Acme Corp")).toBeDefined();
    expect(screen.getByText("Match score 72 · Notes and Draft saved")).toBeDefined();
  });

  it("copes with a job without a title or a score", async () => {
    await open(card(null, "shortlisted", { score: null }));

    expect(screen.getByRole("heading", { name: "Untitled job" })).toBeDefined();
    expect(screen.getByText("Not scored")).toBeDefined();
  });

  it("shows a title from a post as text, not as markup", async () => {
    await open(card("<img src=x onerror=alert(1)>", "offer"));

    expect(screen.getByRole("heading", { name: "<img src=x onerror=alert(1)>" })).toBeDefined();
    expect(document.querySelector("img")).toBeNull();
  });

  it("says when it cannot show everything", async () => {
    fetchMock.mockResolvedValueOnce(board([card("Backend Engineer", "applied")], 130));

    render(<ApplicationsBoard />);

    expect(
      await screen.findByText("Showing the 1 most recently changed of 130 applications."),
    ).toBeDefined();
  });

  it("says how to start when nothing is tracked", async () => {
    fetchMock.mockResolvedValueOnce(board([]));

    render(<ApplicationsBoard />);

    const link = await screen.findByRole("link", { name: "your matches" });
    expect(link.getAttribute("href")).toBe("/");
    expect(screen.queryByRole("region")).toBeNull();
  });

  it("offers another try when the service is down", async () => {
    fetchMock.mockResolvedValueOnce(json(502, { code: "api_unavailable" }));
    render(<ApplicationsBoard />);
    await screen.findByRole("alert");
    fetchMock.mockResolvedValueOnce(board([card("Backend Engineer", "applied")]));

    fireEvent.click(screen.getByRole("button", { name: "Try again" }));

    expect(await screen.findByRole("heading", { name: "Backend Engineer" })).toBeDefined();
  });

  it("sends a visitor without a session to sign in", async () => {
    fetchMock.mockResolvedValueOnce(json(401, { code: "session_ended" }));

    render(<ApplicationsBoard />);

    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/login?notice=session_ended"));
  });
});

describe("moving a card", () => {
  it("sends only the new status, then reads the board again", async () => {
    await open(card("Backend Engineer", "applied"));
    fetchMock.mockResolvedValueOnce(json(200, {}));
    fetchMock.mockResolvedValueOnce(board([card("Backend Engineer", "interview")]));

    move("Backend Engineer", "interview");

    await screen.findByRole("heading", { name: "Interview (1)" });
    expect(calls()).toEqual([
      "GET /api/v1/applications?limit=100",
      `PATCH /api/v1/applications/${ID}`,
      "GET /api/v1/applications?limit=100",
    ]);
    expect(JSON.parse(String(fetchMock.mock.calls[1]![1]?.body))).toEqual({
      status: "interview",
    });
    expect(screen.getByText("Moved Backend Engineer to Interview.")).toBeDefined();
  });

  it("leaves the card where it is and says so when the move fails", async () => {
    await open(card("Backend Engineer", "applied"));
    fetchMock.mockResolvedValueOnce(json(502, { code: "api_unavailable" }));

    move("Backend Engineer", "offer");

    expect(await screen.findByRole("alert")).toBeDefined();
    expect(column(/^Applied/).getByRole("heading", { name: "Backend Engineer" })).toBeDefined();
    const select = screen.getByRole<HTMLSelectElement>("combobox", {
      name: "Move Backend Engineer to",
    });
    expect(select.value).toBe("applied");
    expect(select.disabled).toBe(false);
  });

  it("reads the board again when the application is already gone", async () => {
    await open(card("Backend Engineer", "applied"));
    fetchMock.mockResolvedValueOnce(json(404, { code: "not_found" }));
    fetchMock.mockResolvedValueOnce(board([]));

    move("Backend Engineer", "offer");

    expect(await screen.findByRole("link", { name: "your matches" })).toBeDefined();
  });

  it("sends a lost session to sign in", async () => {
    await open(card("Backend Engineer", "applied"));
    fetchMock.mockResolvedValueOnce(json(401, { code: "session_ended" }));

    move("Backend Engineer", "offer");

    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/login?notice=session_ended"));
  });
});

describe("a card whose post was deleted", () => {
  it("keeps the saved title and company, says so and shows no score", async () => {
    await open(card("Backend Engineer", "applied", { job: null, score: null, has_notes: true }));

    const applied = column(/^Applied/);
    expect(applied.getByRole("link", { name: "Backend Engineer" })).toBeDefined();
    expect(applied.getByText("Acme Corp")).toBeDefined();
    expect(
      applied.getByText("Post deleted, from Invented feed · Notes saved"),
    ).toBeDefined();
    expect(applied.queryByText(/Match score|Not scored/)).toBeNull();
  });

  it("is named after its feed when the post had no title", async () => {
    await open(card(null, "applied", { job: null, score: null }));

    expect(screen.getByRole("link", { name: "Untitled post from Invented feed" })).toBeDefined();
  });
});

describe("reminders", () => {
  const dueCard = (day: string) => card("Backend Engineer", "applied", { follow_up_on: day });
  const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

  async function openDue(day: string) {
    dueMock.mockResolvedValueOnce(board([dueCard(day)]));
    await open(dueCard(day));
    await screen.findByRole("heading", { name: "Time to follow up (1)" });
  }

  it("asks for what is due by the user's today, and shows nothing when nothing is", async () => {
    await open(card("Backend Engineer", "applied", { follow_up_on: dayFromToday(7) }));

    await waitFor(() => expect(dueMock).toHaveBeenCalledTimes(1));
    expect(dueMock.mock.calls[0]![0]).toBe(
      `/api/v1/applications?due_by=${dayFromToday()}&limit=100`,
    );
    expect(screen.queryByRole("heading", { name: /Time to follow up/ })).toBeNull();
    expect(screen.getByText(`Follow up on ${dayText(dayFromToday(7))}`)).toBeDefined();
  });

  it("says since when each one is due, and links to it", async () => {
    await openDue(dayFromToday(-3));

    const since = dayText(dayFromToday(-3));
    expect(screen.getByText(`Acme Corp · due since ${since}`)).toBeDefined();
    expect(screen.getByText(`Follow-up due ${since}`)).toBeDefined(); // on its card
    expect(
      screen.getByRole("link", { name: "Open Backend Engineer" }).getAttribute("href"),
    ).toBe(`/applications/${ID}`);
  });

  it.each([
    ["Remind me in a week: Backend Engineer", () => dayFromToday(7), /reminder set for/],
    ["Done: Backend Engineer", () => null, /reminder removed/],
  ])("%s saves it, says so and reads both lists again", async (name, day, said) => {
    await openDue(dayFromToday());
    expect(screen.getByText("Acme Corp · due today")).toBeDefined();
    fetchMock.mockResolvedValueOnce(json(200, {}));
    fetchMock.mockResolvedValueOnce(board([card("Backend Engineer", "applied")]));

    click(name);

    expect(await screen.findByText(said)).toBeDefined();
    await waitFor(() =>
      expect(screen.queryByRole("heading", { name: /Time to follow up/ })).toBeNull(),
    );
    expect(calls()[1]).toBe(`PATCH /api/v1/applications/${ID}`);
    expect(JSON.parse(String(fetchMock.mock.calls[1]![1]?.body))).toEqual({
      follow_up_on: day(),
    });
    expect(dueMock).toHaveBeenCalledTimes(2);
  });

  it("keeps the reminder and says so when saving fails", async () => {
    await openDue(dayFromToday());
    fetchMock.mockResolvedValueOnce(json(502, { code: "api_unavailable" }));

    click("Done: Backend Engineer");

    expect((await screen.findByRole("alert")).textContent).toContain("not available");
    expect(screen.getByRole("heading", { name: "Time to follow up (1)" })).toBeDefined();
  });

  it("shows the board, and says so, when the reminders cannot be loaded", async () => {
    dueMock.mockResolvedValueOnce(json(502, { code: "api_unavailable" }));

    await open(card("Backend Engineer", "applied"));

    expect((await screen.findByRole("alert")).textContent).toContain(
      "Your reminders could not be loaded.",
    );
    expect(screen.getByRole("heading", { name: "Backend Engineer" })).toBeDefined();
  });
});
