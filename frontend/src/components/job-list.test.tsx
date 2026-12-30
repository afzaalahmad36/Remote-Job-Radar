// All posts here are invented, on example.com.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { type Job, jobsAddress, jobsPath, parseJobFilters } from "@/lib/jobs";
import { filtersAddress, matchesPath, parseFilters } from "@/lib/matches/filters";

import { JobFilterForm, JobList } from "./job-list";
import { MatchFilters } from "./match-filters";

const router = { replace: vi.fn(), push: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const fetchMock = vi.fn<typeof fetch>();
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });

const SOURCE = "3f2b8c1e-9a4d-4e6f-8b2a-1c5d7e9f0a3b";
const JOB = "3f2b8c1e-9a4d-4e6f-8b2a-1c5d7e9f0a3c";

const job = (changes: Partial<Job> = {}): Job => ({
  id: JOB,
  source_id: SOURCE,
  external_id: "x",
  raw_text: "<script>alert(1)</script>\nWe are hiring.",
  posted_at: "2026-11-05T10:00:00Z",
  extraction_status: "extracted",
  created_at: "2026-11-05T10:00:00Z",
  title: "Backend Engineer",
  company: "Example Co",
  stack: ["Python"],
  seniority: "senior",
  salary_min: 90000,
  salary_max: null,
  salary_currency: "USD",
  remote_policy: "remote",
  apply_email: null,
  apply_url: "https://example.com/apply",
  post_url: "https://news.example.com/item?id=1",
  ...changes,
});

/** The API: jobs and sources answer whatever order they are asked in. */
function api(jobs: Job[], total = jobs.length, other?: () => Response): void {
  fetchMock.mockImplementation(async (url, init) => {
    const path = String(url);
    if (init?.method === "POST") return other!();
    if (path.startsWith("/api/v1/sources")) {
      return json(200, { items: [{ id: SOURCE, name: "Example feed" }], total: 1 });
    }
    return json(200, { items: jobs, total, limit: 20, offset: 0 });
  });
}

beforeEach(() => {
  router.replace.mockReset();
  router.push.mockReset();
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(cleanup);

const NO_FILTERS = { page: 1 };

describe("JobList", () => {
  it("shows a job with its facts, state and feed", async () => {
    api([job()]);

    render(<JobList filters={NO_FILTERS} />);

    const card = within(await screen.findByRole("article"));
    // The facts are separate pieces now: company and feed under the title, pills, the date below.
    for (const fact of [
      "Example Co",
      "From Example feed",
      "Remote",
      "Senior",
      "USD from 90,000",
      "Posted 5 Nov 2026",
    ]) {
      expect(card.getByText(fact)).toBeDefined();
    }
    expect(card.getByText("Details extracted")).toBeDefined();
    expect(card.getAllByRole("link").map((link) => link.getAttribute("href"))).toEqual([
      "https://example.com/apply",
      "https://news.example.com/item?id=1",
    ]);
    expect(card.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("shows the post only on request, and only as text", async () => {
    api([job()]);
    const { container } = render(<JobList filters={NO_FILTERS} />);
    await screen.findByRole("article");
    expect(screen.queryByRole("region", { name: "Post text" })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Read the post" }));

    expect(screen.getByRole("region", { name: "Post text" }).textContent).toBe(job().raw_text);
    expect(container.querySelector("script")).toBeNull();
  });

  it("offers no hostile link, and copes with missing facts", async () => {
    api([
      job({
        title: null,
        company: null,
        seniority: "wizard",
        remote_policy: null,
        apply_url: "javascript:alert(1)",
            post_url: "javascript:alert(2)",
      }),
    ]);

    render(<JobList filters={NO_FILTERS} />);

    expect(await screen.findByText("Untitled post")).toBeDefined();
    expect(document.body.textContent).toContain("wizard");
    expect(screen.queryByRole("link", { name: /Apply|original post/ })).toBeNull();
  });

  it.each([
    [() => json(202, { status: "queued" }), "Queued"],
    [() => json(409, { code: "conflict" }), "cannot be retried"],
    [() => json(502, { code: "api_unavailable" }), "not available"],
  ])("retries a failed job", async (answer, words) => {
    api([job({ extraction_status: "extraction_failed" })], 1, answer);
    render(<JobList filters={NO_FILTERS} />);
    await screen.findByRole("article");

    fireEvent.click(screen.getByRole("button", { name: "Try again" }));

    await vi.waitFor(() => expect(document.body.textContent).toContain(words));
    const post = fetchMock.mock.calls.find(([, init]) => init?.method === "POST")!;
    expect(post[0]).toBe(`/api/v1/jobs/${JOB}/extract`);
  });

  it("asks for the chosen feed and page, and links to the others", async () => {
    api([job()], 45);

    render(<JobList filters={{ source: SOURCE, page: 2 }} />);

    await screen.findByText("Page 2 of 3");
    expect(fetchMock.mock.calls[0]![0]).toBe(
      `/api/v1/jobs?limit=20&offset=20&source_id=${SOURCE}`,
    );
    expect(screen.getByRole("link", { name: "Next" }).getAttribute("href")).toBe(
      `/jobs?source=${SOURCE}&page=3`,
    );
  });

  it("points to the sources when there are none", async () => {
    api([]);

    render(<JobList filters={NO_FILTERS} />);

    const link = await screen.findByRole("link", { name: "Add or sync a source" });
    expect(link.getAttribute("href")).toBe("/sources");
  });

  it("sends a lost session to sign in", async () => {
    fetchMock.mockImplementation(async () => json(401, { code: "session_ended" }));

    render(<JobList filters={NO_FILTERS} />);

    await vi.waitFor(() =>
      expect(router.replace).toHaveBeenCalledWith("/login?notice=session_ended"),
    );
  });
});

describe("choosing a source", () => {
  async function choose(): Promise<void> {
    await screen.findByRole("option", { name: "Example feed" });
    fireEvent.change(screen.getByLabelText("Source"), { target: { value: SOURCE } });
    fireEvent.click(screen.getByRole("button", { name: "Apply" }));
  }

  it("filters the jobs", async () => {
    api([]);
    render(<JobFilterForm filters={NO_FILTERS} />);

    await choose();

    expect(router.push).toHaveBeenCalledWith(`/jobs?source=${SOURCE}`);
  });

  it("filters the matches", async () => {
    api([]);
    render(<MatchFilters filters={{ min: null, all: false, page: 3 }} />);

    await choose();

    expect(router.push).toHaveBeenCalledWith(`/?source=${SOURCE}`);
  });

  it("keeps the chosen source while the feeds are unknown", () => {
    fetchMock.mockReturnValue(new Promise(() => undefined));
    render(<JobFilterForm filters={{ source: SOURCE, page: 1 }} />);

    fireEvent.click(screen.getByRole("button", { name: "Apply" }));

    expect(router.push).toHaveBeenCalledWith(`/jobs?source=${SOURCE}`);
  });
});

describe("addresses", () => {
  it("carry only a real id as the source", () => {
    for (const source of ["", "x", "../auth", `${SOURCE}x`]) {
      expect(parseJobFilters({ source }).source).toBeUndefined();
      expect(parseFilters({ source }).source).toBeUndefined();
    }
    expect(jobsAddress(parseJobFilters({}))).toBe("/jobs");
    expect(jobsPath(parseJobFilters({ page: "0" }))).toBe("/api/v1/jobs?limit=20&offset=0");
  });

  it("pass the source on to the matches", () => {
    const filters = parseFilters({ source: SOURCE, min: "50" });

    expect(filtersAddress(filters)).toBe(`/?min=50&source=${SOURCE}`);
    expect(matchesPath(filters)).toBe(
      `/api/v1/matches?limit=20&offset=0&min_score=50&source_id=${SOURCE}`,
    );
  });
});
