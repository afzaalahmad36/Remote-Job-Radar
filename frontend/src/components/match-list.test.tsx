import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { type Match, type MatchPage, salary, warnings } from "@/lib/matches/format";

import { MatchFilters } from "./match-filters";
import { MatchList } from "./match-list";

const router = { replace: vi.fn(), push: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const fetchMock = vi.fn<typeof fetch>();
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
const NO_FILTERS = { min: null, all: false, page: 1 };

function match(changes: Partial<Match> = {}, job: Partial<Match["job"]> = {}): Match {
  return {
    job: {
      id: "3f2b8c1e-9a4d-4e6f-8b2a-1c5d7e9f0a3b",
      source_id: "3f2b8c1e-9a4d-4e6f-8b2a-1c5d7e9f0a3c",
      title: "Backend Engineer",
      company: "Example Co",
      stack: ["Python", "Docker"],
      seniority: "senior",
      remote_policy: "remote",
      salary_min: 90000,
      salary_max: 120000,
      salary_currency: "USD",
      salary_period: "year",
      posted_at: "2026-11-05T23:30:00Z",
      apply_email: "jobs@example.com",
      apply_url: "https://example.com/apply",
  post_url: "https://news.example.com/item?id=1",
      ...job,
    },
    score: 75,
    filters_failed: false,
    missing_skills: ["Docker"],
    scorer_version: "score_v1",
    updated_at: "2026-11-06T00:00:00Z",
    note_codes: ["no_embedding"],
    ...changes,
  };
}

function page(items: Match[], changes: Partial<MatchPage> = {}): MatchPage {
  const scoring = {
    state: "up_to_date" as const,
    requested_at: null,
    finished_at: null,
    failure_count: 0,
    max_attempts: 3,
    error: null,
    embeddings_enabled: true,
  };
  return { items, total: items.length, limit: 20, offset: 0, scoring, ...changes };
}

const answer = (body: MatchPage) => fetchMock.mockResolvedValue(json(200, body));

beforeEach(() => {
  router.replace.mockReset();
  router.push.mockReset();
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(cleanup);

describe("MatchList", () => {
  it("shows a match with its score, facts, warnings, skills and links", async () => {
    answer(page([match()]));

    render(<MatchList filters={NO_FILTERS} />);

    const card = within(await screen.findByRole("article"));
    expect(card.getByRole("heading").textContent).toBe("Backend Engineer");
    expect(card.getByText("75")).toBeDefined();
    // The facts are separate pieces now: the company under the title, pills, the date below.
    for (const fact of [
      "Example Co",
      "Remote",
      "Senior",
      "USD 90,000–120,000 per year",
      "Posted 5 Nov 2026",
    ]) {
      expect(card.getByText(fact)).toBeDefined();
    }
    expect(card.getByRole("list", { name: "Warnings" }).textContent).toBe(
      "Limited information: skills only",
    );
    const skills = card.getByRole("list", { name: "Skills the job lists" });
    expect([...skills.children].map((item) => item.textContent)).toEqual([
      "Python",
      "Docker (missing)",
    ]);
    const apply = card.getByRole("link", { name: "Apply on example.com" });
    expect(apply.getAttribute("rel")).toBe("noopener noreferrer");
    expect(apply.getAttribute("target")).toBe("_blank");
    expect(card.getByRole("link", { name: "Email jobs@example.com" })).toBeDefined();
    expect(card.getByRole("link", { name: "View original post" }).getAttribute("href")).toBe(
      "https://news.example.com/item?id=1",
    );
    expect(fetchMock.mock.calls[0]![0]).toBe("/api/v1/matches?limit=20&offset=0");
  });

  it("shows hostile post text as text, and offers no hostile link", async () => {
    const hostile = '<img src=x onerror="alert(1)">';
    answer(
      page([
        match(
          {},
          {
            title: hostile,
            apply_url: "javascript:alert(1)",
            post_url: "javascript:alert(2)",
            apply_email: "a@example.com?bcc=b@example.com",
          },
        ),
      ]),
    );

    const { container } = render(<MatchList filters={NO_FILTERS} />);

    expect((await screen.findByRole("heading")).textContent).toBe(hostile);
    expect(container.querySelector("img")).toBeNull();
    expect(screen.queryByRole("link")).toBeNull();
  });

  it.each([
    [
      page([], { scoring: { ...page([]).scoring, state: "no_cv" } }),
      NO_FILTERS,
      "Upload a CV to see matches.",
    ],
    [page([]), NO_FILTERS, "Jobs that fail your preferences are hidden"],
    [page([]), { min: 90, all: true, page: 1 }, "Clear the filters"],
  ])("explains an empty list", async (body, filters, words) => {
    answer(body);

    const { container } = render(<MatchList filters={filters} />);

    await vi.waitFor(() => expect(container.textContent).toContain(words));
  });

  it("links to the other pages, keeping the filters", async () => {
    answer(page([match()], { total: 45 }));

    render(<MatchList filters={{ min: 50, all: false, page: 2 }} />);

    expect(await screen.findByText("Page 2 of 3")).toBeDefined();
    expect(screen.getByRole("link", { name: "Previous" }).getAttribute("href")).toBe("/?min=50");
    expect(screen.getByRole("link", { name: "Next" }).getAttribute("href")).toBe("/?min=50&page=3");
  });

  it("sends a lost session to sign in", async () => {
    fetchMock.mockResolvedValue(json(401, { code: "session_ended" }));

    render(<MatchList filters={NO_FILTERS} />);

    await vi.waitFor(() =>
      expect(router.replace).toHaveBeenCalledWith("/login?notice=session_ended"),
    );
  });

  it("offers another try after a failure", async () => {
    fetchMock.mockResolvedValueOnce(json(502, { code: "api_unavailable" }));
    render(<MatchList filters={NO_FILTERS} />);
    await screen.findByRole("alert");
    answer(page([match()]));

    fireEvent.click(screen.getByRole("button", { name: "Try again" }));

    expect(await screen.findByRole("article")).toBeDefined();
  });

  it("cancels its request when the page is left", () => {
    fetchMock.mockReturnValue(new Promise(() => undefined));
    const { unmount } = render(<MatchList filters={NO_FILTERS} />);

    unmount();

    expect(fetchMock.mock.calls[0]![1]?.signal?.aborted).toBe(true);
  });
});

describe("MatchFilters", () => {
  it("puts the chosen filters into the address, from page 1", () => {
    render(<MatchFilters filters={{ min: null, all: false, page: 3 }} />);

    fireEvent.change(screen.getByLabelText("Minimum score"), { target: { value: "60" } });
    fireEvent.click(screen.getByLabelText("Show jobs that fail my filters"));
    fireEvent.click(screen.getByRole("button", { name: "Apply" }));

    expect(router.push).toHaveBeenCalledWith("/?min=60&all=1");
  });
});

describe("wording", () => {
  it("warns for every note code, and says when the explanation cannot be read", () => {
    const all = match({
      note_codes: [
        "filters_failed",
        "no_job_stack",
        "no_cv_skills",
        "no_embedding",
        "not_english",
        "skills_truncated",
      ],
    });

    // The two "skills only" codes share one badge; with embeddings off it is not on the card.
    expect(warnings(all, true)).toHaveLength(5);
    expect(warnings(all, false)).toHaveLength(4);
    expect(warnings(all, true).every(Boolean)).toBe(true);
    expect(warnings(match({ note_codes: [] }), true)).toEqual([]);
    expect(warnings(match({ note_codes: null }), true)).toEqual(["Explanation outdated"]);
    expect(warnings(match({ note_codes: null, filters_failed: true }), true)).toEqual([
      "Fails a filter",
      "Explanation outdated",
    ]);
  });

  it.each([
    [{ salary_min: null, salary_max: null }, null],
    [{ salary_min: null }, "USD up to 120,000 per year"],
    [{ salary_max: null }, "USD from 90,000 per year"],
    [{ salary_max: 90000 }, "USD 90,000 per year"],
    [{ salary_currency: null, salary_period: null }, "90,000–120,000"],
  ])("words a salary %j", (changes, words) => {
    expect(salary(match({}, changes).job)).toBe(words);
  });
});

describe("a score made from skills only", () => {
  const OFF = "Scores use skills only because embeddings are off.";
  const off = (items: Match[]) =>
    page(items, { scoring: { ...page([]).scoring, embeddings_enabled: false } });
  const second = match({ note_codes: ["no_embedding", "skills_truncated"] }, { id: "second" });

  it.each(["no_embedding", "not_english"] as const)("is flagged on its card (%s)", (code) => {
    expect(warnings(match({ note_codes: [code] }), true)).toEqual([
      "Limited information: skills only",
    ]);
  });

  it("is flagged once, next to the other warnings", () => {
    const both = match({ note_codes: ["no_embedding", "not_english", "filters_failed"] });

    expect(warnings(both, true)).toEqual(["Limited information: skills only", "Fails a filter"]);
  });

  it("is not claimed for a score that used the text, or an unreadable explanation", () => {
    expect(warnings(match({ note_codes: ["no_job_stack"] }), true)).toEqual([
      "No technologies listed",
    ]);
    expect(warnings(match({ note_codes: null }), true)).toEqual(["Explanation outdated"]);
  });

  it("with embeddings off is said once for the page, not on every card", async () => {
    answer(off([match(), second]));

    render(<MatchList filters={NO_FILTERS} />);

    expect(await screen.findByText(OFF)).toBeDefined();
    expect(screen.queryByText("Limited information: skills only")).toBeNull();
    expect(screen.getByText("Some skills not shown")).toBeDefined(); // other warnings stay
  });

  it("claims less when a stored score used an embedding", async () => {
    answer(off([match(), match({ note_codes: [] }, { id: "second" })]));

    render(<MatchList filters={NO_FILTERS} />);

    expect(
      await screen.findByText("Embeddings are off, so new jobs are scored on skills only."),
    ).toBeDefined();
    expect(screen.queryByText(OFF)).toBeNull();
  });

  it("with embeddings on gets no page notice", async () => {
    answer(page([match({ note_codes: ["not_english"] })]));

    render(<MatchList filters={NO_FILTERS} />);

    expect(await screen.findByText("Limited information: skills only")).toBeDefined();
    expect(screen.queryByText(/embeddings are off/i)).toBeNull();
  });
});
