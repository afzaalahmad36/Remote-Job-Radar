import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { MAX_SKILLS, SkillsEditor, type SkillsView } from "./skills-editor";

const router = { replace: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const fetchMock = vi.fn<typeof fetch>();
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });

const view = (changes: Partial<SkillsView> = {}): SkillsView => ({
  skills: ["Python", "Docker"],
  edited: false,
  suggestions: { years_of_experience: null, seniority: null },
  updated_at: "2026-11-02T00:00:00Z",
  ...changes,
});

const listed = () =>
  [...(screen.queryByRole("list", { name: "Your skills" })?.querySelectorAll("li span") ?? [])].map(
    (item) => item.textContent,
  );
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const type = (value: string) =>
  fireEvent.change(screen.getByLabelText("Add a skill"), { target: { value } });
const saveButton = () => screen.getByRole("button", { name: "Save skills" }) as HTMLButtonElement;

async function open(first: SkillsView = view()) {
  fetchMock.mockResolvedValueOnce(json(200, first));
  render(<SkillsEditor />);
  await screen.findByRole("button", { name: "Save skills" });
}

beforeEach(() => {
  router.replace.mockReset();
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(cleanup);

describe("SkillsEditor", () => {
  it("shows the skills and the guesses, labelled as not scoring", async () => {
    await open(
      view({
        suggestions: {
          years_of_experience: { value: 6, match: "years phrase" },
          seniority: { value: "senior", match: "title keyword in the first lines" },
        },
      }),
    );

    expect(listed()).toEqual(["Python", "Docker"]);
    expect(document.body.textContent).toContain("never affect a score");
    expect(screen.getByText("Years of experience: 6")).toBeDefined();
    expect(screen.getByText("Level: Senior")).toBeDefined();
    expect(saveButton().disabled).toBe(true);
  });

  it("adds and removes on screen, and sends the whole list on save", async () => {
    await open();

    click("Remove Docker");
    type("  postgres   sql ");
    click("Add");
    type("PYTHON"); // already there
    click("Add");

    expect(listed()).toEqual(["Python", "postgres sql"]);
    expect(document.body.textContent).toContain("not saved");
    expect(fetchMock).toHaveBeenCalledTimes(1);

    fetchMock.mockResolvedValueOnce(
      json(200, view({ skills: ["Python", "PostgreSQL"], edited: true })),
    );
    click("Save skills");

    expect(await screen.findByText(/Skills saved/)).toBeDefined();
    const [url, init] = fetchMock.mock.calls[1]!;
    expect(url).toBe("/api/v1/cv/skills");
    expect(init?.method).toBe("PUT");
    expect(JSON.parse(String(init?.body))).toEqual({ skills: ["Python", "postgres sql"] });
    expect(listed()).toEqual(["Python", "PostgreSQL"]); // as the API spells it
    expect(saveButton().disabled).toBe(true);
  });

  it("does not grow past the API's limit", async () => {
    await open(view({ skills: Array.from({ length: MAX_SKILLS }, (_, i) => `skill ${i}`) }));

    type("one more");
    click("Add");

    expect(listed()).toHaveLength(MAX_SKILLS);
    expect(screen.getByRole("alert").textContent).toContain("at most 100");
  });

  it.each([
    [422, "invalid_input", "at most 100"],
    [502, "api_unavailable", "not available"],
  ])("keeps the edits when saving fails with %i", async (status, code, words) => {
    await open();
    click("Remove Docker");
    fetchMock.mockResolvedValueOnce(json(status, { code }));

    click("Save skills");

    expect((await screen.findByRole("alert")).textContent).toContain(words);
    expect(listed()).toEqual(["Python"]);
    expect(saveButton().disabled).toBe(false);
  });

  it("can save an empty list", async () => {
    await open(view({ skills: ["Python"] }));

    click("Remove Python");
    fetchMock.mockResolvedValueOnce(json(200, view({ skills: [], edited: true })));
    click("Save skills");

    await screen.findByText(/Skills saved/);
    expect(JSON.parse(String(fetchMock.mock.calls[1]![1]?.body))).toEqual({ skills: [] });
  });
});
