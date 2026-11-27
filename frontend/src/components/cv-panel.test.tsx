// Everything here is invented: no real CV is used anywhere.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useEffect } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CvPanel } from "./cv-panel";
import { type Cv, MAX_CV_BYTES } from "./cv-upload";

const router = { replace: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));

// The skills editor has its own tests. Here: only whether it is there, and read afresh.
const skillsMounted = vi.fn();
function SkillsStub() {
  useEffect(() => void skillsMounted(), []);
  return <p>skills editor</p>;
}
vi.mock("@/components/skills-editor", () => ({ SkillsEditor: () => <SkillsStub /> }));

const fetchMock = vi.fn<typeof fetch>();
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });

const CV: Cv = {
  id: "3f2b8c1e-9a4d-4e6f-8b2a-1c5d7e9f0a3b",
  source_format: "pdf",
  page_count: 2,
  char_count: 1234,
  text: "Alex Example\n<b>not markup</b>\n[email]",
  created_at: "2026-11-01T00:00:00Z",
  updated_at: "2026-11-02T00:00:00Z",
};
const NO_CV = () => json(404, { code: "not_found" });

/** Answers in the order given. */
function answers(...responses: Response[]): void {
  for (const response of responses) fetchMock.mockResolvedValueOnce(response);
}

const file = (content: BlobPart = "invented", type = "text/plain") =>
  new File([content], "my-private-name.txt", { type });

function choose(chosen: File): void {
  fireEvent.change(screen.getByLabelText(/PDF or plain text/), { target: { files: [chosen] } });
}
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
/** The calls after the first one, which loads the CV. */
const sent = () => fetchMock.mock.calls.slice(1);

beforeEach(() => {
  skillsMounted.mockReset();
  router.replace.mockReset();
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(cleanup);

describe("CvPanel", () => {
  it("has the skills editor only with a CV, and reads it again after a new upload", async () => {
    answers(NO_CV(), json(200, CV), json(200, { ...CV, updated_at: "2026-11-03T00:00:00Z" }));
    render(<CvPanel />);
    await screen.findByRole("button", { name: "Upload" });
    expect(screen.queryByText("skills editor")).toBeNull();

    choose(file());
    click("Upload");
    await screen.findByText("skills editor");
    choose(file());
    click("Upload");
    click("Yes, replace it");

    await vi.waitFor(() => expect(skillsMounted).toHaveBeenCalledTimes(2));
  });

  it("shows the stored CV, with its text as plain text", async () => {
    answers(json(200, CV));

    const { container } = render(<CvPanel />);

    expect(await screen.findByText("Stored CV")).toBeDefined();
    expect(container.textContent).toContain("PDF · 2 pages · 1,234 characters · saved 2 Nov 2026");
    expect(container.querySelector("pre")?.textContent).toBe(CV.text);
    expect(container.querySelector("b")).toBeNull();
    expect(container.querySelector("details")?.open).toBe(false);
  });

  it("uploads a first CV straight away, as the file's bytes", async () => {
    answers(NO_CV(), json(200, CV));
    render(<CvPanel />);
    await screen.findByRole("button", { name: "Upload" });
    const chosen = file();

    choose(chosen);
    click("Upload");

    expect(await screen.findByText(/CV saved/)).toBeDefined();
    const [url, init] = sent()[0]!;
    expect(url).toBe("/api/v1/cv");
    expect(init?.method).toBe("PUT");
    expect(init?.body).toBe(chosen);
    expect(init?.headers).toEqual({ "Content-Type": "text/plain" });
    expect(JSON.stringify([url, init?.headers])).not.toContain("private-name");
    expect(screen.getByText("Stored CV")).toBeDefined();
  });

  it.each([
    ["application/pdf", "application/pdf"],
    ["text/markdown", "application/octet-stream"],
    ["", "application/octet-stream"],
  ])("sends a %j file as %s", async (type, sentType) => {
    answers(NO_CV(), json(200, CV));
    render(<CvPanel />);
    await screen.findByRole("button", { name: "Upload" });

    choose(file("x", type));
    click("Upload");

    await screen.findByText(/CV saved/);
    expect(sent()[0]![1]?.headers).toEqual({ "Content-Type": sentType });
  });

  it("asks before replacing, and can be cancelled", async () => {
    answers(json(200, CV), json(200, CV));
    render(<CvPanel />);
    await screen.findByText("Stored CV");

    choose(file());
    click("Upload");

    expect(screen.getByRole("alert").textContent).toContain("Skills you edited are discarded");
    expect(sent()).toHaveLength(0);

    click("Cancel");
    expect(sent()).toHaveLength(0);

    click("Upload");
    click("Yes, replace it");
    await screen.findByText(/CV saved/);
    expect(sent()).toHaveLength(1);
  });

  it.each([
    [file(new Uint8Array(MAX_CV_BYTES + 1)), "larger than 2 MB"],
    [null, "Choose a file first"],
  ])("does not send what it can already refuse", async (chosen, words) => {
    answers(NO_CV());
    render(<CvPanel />);
    await screen.findByRole("button", { name: "Upload" });

    if (chosen) choose(chosen);
    click("Upload");

    expect(screen.getByRole("alert").textContent).toContain(words);
    expect(sent()).toHaveLength(0);
  });

  it.each([
    [422, { code: "cv_unreadable", message: "The PDF has no text." }, "The PDF has no text."],
    [413, { code: "too_large" }, "larger than 2 MB"],
    [415, { code: "unsupported_type" }, "PDF or a plain text file"],
    [429, { code: "rate_limited" }, "Too many attempts"],
    [502, { code: "api_unavailable" }, "not available"],
  ])("explains a failed upload (%i)", async (status, body, words) => {
    answers(NO_CV(), json(status, body));
    render(<CvPanel />);
    await screen.findByRole("button", { name: "Upload" });

    choose(file());
    click("Upload");

    expect((await screen.findByRole("alert")).textContent).toContain(words);
    expect(screen.queryByText(/CV saved/)).toBeNull();
  });

  it("deletes only after a second click", async () => {
    answers(json(200, CV), new Response(null, { status: 204 }));
    render(<CvPanel />);
    await screen.findByText("Stored CV");

    click("Delete CV");
    click("Keep it");
    expect(sent()).toHaveLength(0);

    click("Delete CV");
    click("Yes, delete it");

    expect(await screen.findByText(/were deleted/)).toBeDefined();
    expect(sent()[0]![1]?.method).toBe("DELETE");
    expect(screen.queryByText("Stored CV")).toBeNull();
  });

  it("keeps showing the CV when deleting fails", async () => {
    answers(json(200, CV), json(502, { code: "api_unavailable" }));
    render(<CvPanel />);
    await screen.findByText("Stored CV");

    click("Delete CV");
    click("Yes, delete it");

    await vi.waitFor(() => expect(document.body.textContent).toContain("not available"));
    expect(screen.getByText("Stored CV")).toBeDefined();
  });

  it("sends a lost session to sign in", async () => {
    answers(json(401, { code: "session_ended" }));

    render(<CvPanel />);

    await vi.waitFor(() =>
      expect(router.replace).toHaveBeenCalledWith("/login?notice=session_ended"),
    );
  });

  it("writes nothing to the console or browser storage", async () => {
    const spies = (["log", "info", "warn", "error", "debug"] as const).map((level) =>
      vi.spyOn(console, level),
    );
    const store = vi.spyOn(Storage.prototype, "setItem");
    answers(json(200, CV), json(422, { code: "cv_unreadable", message: "No." }));
    render(<CvPanel />);
    await screen.findByText("Stored CV");

    choose(file());
    click("Upload");
    click("Yes, replace it");
    await screen.findByText("No.");

    for (const spy of [...spies, store]) expect(spy).not.toHaveBeenCalled();
  });
});
