// All feeds here are invented, on example.com.
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { addressProblem, type Source, syncTime } from "@/lib/sources";

import { SourcesPanel } from "./sources-panel";
import { SYNC_CHECK_MS, SYNC_CHECKS } from "./source-sync";

const router = { replace: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const fetchMock = vi.fn<typeof fetch>();
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
const ID = "3f2b8c1e-9a4d-4e6f-8b2a-1c5d7e9f0a3b";

const source = (changes: Partial<Source> = {}): Source => ({
  id: ID,
  type: "rss",
  name: "Example feed",
  config: { url: "https://example.com/jobs.rss" },
  is_active: true,
  last_synced_at: "2026-12-01T09:30:00Z",
  last_error: null,
  created_at: "2026-11-01T00:00:00Z",
  updated_at: "2026-12-01T09:30:00Z",
  ...changes,
});
const listOf = (...items: Source[]) =>
  json(200, { items, total: items.length, limit: 100, offset: 0 });

const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const calls = () => fetchMock.mock.calls.map(([url, init]) => `${init?.method ?? "GET"} ${url}`);
const sentBody = (n: number) => JSON.parse(String(fetchMock.mock.calls[n]![1]?.body)) as unknown;
const card = () => within(screen.getByRole("article"));

async function open(...items: Source[]) {
  fetchMock.mockResolvedValueOnce(listOf(...items));
  const view = render(<SourcesPanel />);
  await screen.findByRole("button", { name: "Add feed" });
  return view;
}

function fill(name: string, url: string) {
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: name } });
  fireEvent.change(screen.getByLabelText("Feed address"), { target: { value: url } });
}

beforeEach(() => {
  router.replace.mockReset();
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("the list", () => {
  it("shows a feed with its state, as plain text", async () => {
    const { container } = await open(
      source({ name: "<b>feed</b>", last_error: "The server answered 404" }),
    );

    expect(card().getByRole("heading").textContent).toBe("<b>feed</b>");
    expect(container.querySelector("b")).toBeNull();
    expect(container.textContent).toContain("Last synced: 1 Dec 2026, 09:30 UTC");
    expect(container.textContent).toContain("Last sync failed: The server answered 404");
    expect(calls()).toEqual(["GET /api/v1/sources?limit=100"]);
  });
});

describe("adding a feed", () => {
  it("sends an RSS source and lists it", async () => {
    await open();
    fetchMock.mockResolvedValueOnce(json(201, source()));

    fill("  Example feed ", " https://example.com/jobs.rss ");
    click("Add feed");

    await screen.findByRole("article");
    expect(calls()[1]).toBe("POST /api/v1/sources");
    expect(sentBody(1)).toEqual({
      type: "rss",
      name: "Example feed",
      config: { url: "https://example.com/jobs.rss" },
    });
    expect((screen.getByLabelText("Feed address") as HTMLInputElement).value).toBe("");
  });

  it.each([
    ["", "https://example.com/a", "Give the feed a name"],
    ["a", "", "public http or https"],
    ["a", "example.com/jobs", "public http or https"],
    ["a", "file:///etc/passwd", "public http or https"],
    ["a", "javascript:alert(1)", "public http or https"],
  ])("does not send name %j with address %j", async (name, url, words) => {
    await open();

    fill(name, url);
    click("Add feed");

    expect(screen.getByRole("alert").textContent).toContain(words);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it.each([
    [409, "conflict", "already have a feed"],
    [422, "invalid_input", "public http or https"],
    [429, "rate_limited", "Too many attempts"],
  ])("explains the API's %i in our words", async (status, code, words) => {
    await open();
    fetchMock.mockResolvedValueOnce(json(status, { code }));

    fill("a", "http://10.0.0.1/feed");
    click("Add feed");

    expect((await screen.findByRole("alert")).textContent).toContain(words);
    expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe("a");
  });
});

describe("companies", () => {
  const company = (changes: Partial<Source> = {}): Source =>
    source({
      type: "company_board",
      name: "Acme",
      config: {
        url: "https://jobs.lever.co/acme",
        title_words: ["engineer", "developer"],
        location_words: [],
      },
      ...changes,
    });
  const type = (label: string, value: string) =>
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  const valueOf = (label: string) => (screen.getByLabelText(label) as HTMLInputElement).value;
  const inCard = (label: string) => card().getByLabelText<HTMLInputElement>(label);

  function fillCompany(name = "Acme", url = "https://jobs.lever.co/acme") {
    type("Company name", name);
    type("Jobs page address", url);
  }

  it("sends the page and the words as lists, and keeps the words for the next company", async () => {
    await open();
    fetchMock.mockResolvedValueOnce(json(201, company()));

    fillCompany("  Acme ", " https://jobs.lever.co/acme/123 ");
    type("Words in the job title", " engineer,  full   stack ,, ");
    type("Words in the location", "remote");
    click("Add company");

    await screen.findByRole("article");
    expect(calls()[1]).toBe("POST /api/v1/sources");
    expect(sentBody(1)).toEqual({
      type: "company_board",
      name: "Acme",
      config: {
        url: "https://jobs.lever.co/acme/123",
        title_words: ["engineer", "full stack"],
        location_words: ["remote"],
      },
    });
    expect([valueOf("Company name"), valueOf("Jobs page address")]).toEqual(["", ""]);
    expect(valueOf("Words in the location")).toBe("remote");
  });

  it("does not send what the API would refuse", async () => {
    await open();
    const says = () => screen.getByRole("alert").textContent;

    fillCompany("", "https://jobs.lever.co/acme");
    click("Add company");
    expect(says()).toContain("Give the company's name");
    fillCompany("Acme", "jobs.lever.co/acme");
    click("Add company");
    expect(says()).toContain("Greenhouse, Lever or Ashby");
    fillCompany();
    type("Words in the location", "x".repeat(51));
    click("Add company");
    expect(says()).toContain("at most 20 entries of 50 characters");

    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it.each([
    [409, { code: "conflict" }, "You already follow this company."],
    [422, { code: "invalid_input" }, "Greenhouse, Lever or Ashby"],
    [409, { code: "quota_exceeded", message: "The limit of 20 sources." }, "limit of 20 sources"],
  ])("explains the API's %i %j", async (status, body, words) => {
    await open();
    fetchMock.mockResolvedValueOnce(json(status, body));

    fillCompany();
    click("Add company");

    expect((await screen.findByRole("alert")).textContent).toContain(words);
    expect(valueOf("Company name")).toBe("Acme");
  });

  it("shows the words on the card, and none on a feed's", async () => {
    await open(company());
    expect(card().getAllByRole("definition").map((d) => d.textContent)).toEqual([
      "engineer, developer",
      "All",
    ]);

    cleanup();
    await open(source());
    expect(screen.queryByRole("button", { name: "Change words" })).toBeNull();
  });

  it("changes the words and sends the address with them", async () => {
    await open(company());
    const config = {
      url: "https://jobs.lever.co/acme",
      title_words: ["engineer", "developer"],
      location_words: ["remote", "Poland"],
    };
    fetchMock.mockResolvedValueOnce(json(200, company({ config })));

    click("Change words");
    expect(inCard("Words in the job title").value).toBe("engineer, developer");
    fireEvent.change(inCard("Words in the location"), { target: { value: "remote, Poland" } });
    click("Save words");

    await card().findByText(/^Words saved\./);
    expect(calls()[1]).toBe(`PATCH /api/v1/sources/${ID}`);
    expect(sentBody(1)).toEqual({ config });
    expect(card().getByText("remote, Poland")).toBeDefined();
    expect(card().queryByRole("button", { name: "Save words" })).toBeNull();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Change words" }));
  });

  it("changes nothing on Cancel, and keeps the typed words when saving fails", async () => {
    await open(company());

    click("Change words");
    fireEvent.change(inCard("Words in the location"), { target: { value: "Spain" } });
    click("Cancel");
    click("Change words");
    expect(inCard("Words in the location").value).toBe("");
    expect(fetchMock).toHaveBeenCalledTimes(1);

    fetchMock.mockResolvedValueOnce(json(502, { code: "api_unavailable" }));
    fireEvent.change(inCard("Words in the location"), { target: { value: "Spain" } });
    click("Save words");
    expect((await card().findByRole("alert")).textContent).toContain("not available");
    expect(inCard("Words in the location").value).toBe("Spain");
  });

  it("asks before deleting, about a company", async () => {
    await open(company());

    click("Delete");

    expect(screen.getByRole("alert").textContent).toContain("Delete this company?");
  });
});

describe("limits", () => {
  it("says which limit was reached, in the API's words, and keeps what was typed", async () => {
    await open();
    const words = "You have reached the limit of 20 sources. Delete one to add another.";
    fetchMock.mockResolvedValueOnce(json(409, { code: "quota_exceeded", message: words }));

    fill("a", "https://example.com/new.rss");
    click("Add feed");

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe(words);
    expect(alert.textContent).not.toContain("already have a feed"); // a 409 that is not a duplicate
    expect((screen.getByLabelText("Name") as HTMLInputElement).value).toBe("a");
  });

  it("keeps a duplicate feed a duplicate", async () => {
    await open();
    fetchMock.mockResolvedValueOnce(json(409, { code: "conflict" }));

    fill("a", "https://example.com/jobs.rss");
    click("Add feed");

    expect((await screen.findByRole("alert")).textContent).toContain("already have a feed");
  });

  it("shows the notice that posts were left out as a notice, not as a failed sync", async () => {
    const notice = "Job limit reached (5000). New posts are not stored: delete a source to make room.";
    await open(source({ last_error: notice }));

    const shown = card().getByText(notice);
    expect(shown.getAttribute("role")).toBe("status"); // a notice, announced politely
    expect(shown.className).toContain("amber"); // not the red of a failure
    expect(document.body.textContent).not.toContain("Last sync failed");
  });

  it("still shows any other last_error as a failed sync", async () => {
    await open(source({ last_error: "Timed out" }));

    const shown = card().getByText("Last sync failed: Timed out");
    expect(shown.getAttribute("role")).toBeNull();
    expect(shown.className).toContain("rose");
  });
});

describe("pausing and deleting", () => {
  it("pauses and resumes", async () => {
    await open(source());
    fetchMock.mockResolvedValueOnce(json(200, source({ is_active: false })));

    click("Pause");
    await screen.findByRole("button", { name: "Resume" });
    fetchMock.mockResolvedValueOnce(json(200, source()));
    click("Resume");
    await screen.findByRole("button", { name: "Pause" });

    expect(calls()[1]).toBe(`PATCH /api/v1/sources/${ID}`);
    expect([sentBody(1), sentBody(2)]).toEqual([{ is_active: false }, { is_active: true }]);
  });

  it("deletes only after a warning about the jobs", async () => {
    await open(source());

    click("Delete");
    expect(screen.getByRole("alert").textContent).toContain(
      "Its jobs and their scores are deleted",
    );
    expect(screen.getByRole("alert").textContent).toContain(
      "Applications you track stay on your board",
    );
    click("Keep it");
    expect(fetchMock).toHaveBeenCalledTimes(1);

    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }));
    click("Delete");
    click("Yes, delete it");

    await screen.findByText(/^No sources yet/);
    expect(calls()[1]).toBe(`DELETE /api/v1/sources/${ID}`);
  });

  it("offers pausing instead", async () => {
    await open(source());
    fetchMock.mockResolvedValueOnce(json(200, source({ is_active: false })));

    click("Delete");
    click("Pause instead");

    await screen.findByRole("button", { name: "Resume" });
    expect(calls()[1]).toBe(`PATCH /api/v1/sources/${ID}`);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("keeps the feed when deleting fails", async () => {
    await open(source());
    fetchMock.mockResolvedValueOnce(json(502, { code: "api_unavailable" }));

    click("Delete");
    click("Yes, delete it");

    await vi.waitFor(() => expect(document.body.textContent).toContain("not available"));
    expect(screen.getByRole("article")).toBeDefined();
  });
});

describe("Sync now", () => {
  const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

  async function sync(afterwards: () => Response, before = source()) {
    await open(before);
    vi.useFakeTimers();
    fetchMock.mockResolvedValueOnce(json(202, { source_id: ID, status: "queued" }));
    fetchMock.mockImplementation(async () => afterwards());
    await act(async () => click("Sync now"));
  }

  it("waits until the source shows a new sync", async () => {
    await sync(() => json(200, source()));
    await pass(SYNC_CHECK_MS * 2);
    expect(card().getByRole("status").textContent).toBe("Syncing…");

    fetchMock.mockImplementation(async () =>
      json(200, source({ last_synced_at: "2026-12-01T10:00:00Z" })),
    );
    await pass(SYNC_CHECK_MS * 5);

    expect(card().getByRole("status").textContent).toContain("Synced.");
    expect(document.body.textContent).toContain("10:00 UTC");
    expect(calls().slice(1)).toEqual([
      `POST /api/v1/sources/${ID}/sync`,
      ...Array(3).fill(`GET /api/v1/sources/${ID}`),
    ]);
  });

  it("shows a new failure", async () => {
    await sync(() => json(200, source({ last_error: "Timed out" })));

    await pass(SYNC_CHECK_MS);

    expect(card().getByRole("status").textContent).toContain("The sync failed.");
    expect(document.body.textContent).toContain("Last sync failed: Timed out");
  });

  it("does not call a sync that stored fewer posts a plain success", async () => {
    const notice = "Job limit reached (5000). New posts are not stored: delete a source to make room.";
    await sync(() =>
      json(200, source({ last_synced_at: "2026-12-01T10:00:00Z", last_error: notice })),
    );

    await pass(SYNC_CHECK_MS);

    const said = card().getByText(/^Synced, but some new posts were not stored/);
    expect(said.textContent).toContain("your limit of stored posts is reached");
    expect(document.body.textContent).not.toContain("New posts appear under Jobs");
  });

  it("does not claim a result it cannot see", async () => {
    const failing = source({ last_error: "Timed out" });
    await sync(() => json(200, failing), failing); // the same error again

    await pass(SYNC_CHECK_MS * (SYNC_CHECKS + 5));

    expect(card().getByRole("status").textContent).toContain("No new result yet");
    expect(fetchMock).toHaveBeenCalledTimes(2 + SYNC_CHECKS);

    click("Check again");
    await pass(SYNC_CHECK_MS);
    expect(fetchMock).toHaveBeenCalledTimes(3 + SYNC_CHECKS);
  });

  it("says when the sync could not be asked for", async () => {
    await open(source());
    fetchMock.mockResolvedValueOnce(json(429, { code: "rate_limited" }));

    click("Sync now");

    await vi.waitFor(() => expect(document.body.textContent).toContain("Too many attempts"));
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});

describe("helpers", () => {
  it("accept web addresses only", () => {
    expect(addressProblem("http://example.com/a")).toBeNull();
    expect(addressProblem("ftp://example.com/a")).not.toBeNull();
  });

  it("word a missing sync time", () => {
    expect(syncTime(null)).toBe("never");
    expect(syncTime("nonsense")).toBe("never");
  });
});
