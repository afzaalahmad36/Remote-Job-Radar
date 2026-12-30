// All jobs and notes here are invented.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { ApplicationDetail } from "@/lib/applications";

import { dayFromToday } from "@/lib/follow-up";

import { ApplicationView } from "./application-view";

const router = { replace: vi.fn(), push: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const fetchMock = vi.fn<typeof fetch>();
const writeText = vi.fn<(text: string) => Promise<void>>();
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
const ID = "3f2b8c1e-9a4d-4e6f-8b2a-1c5d7e9f0a3b";
const AT = "2026-12-01T09:30:00Z";

const application = (changes: Partial<ApplicationDetail> = {}): ApplicationDetail => ({
  id: ID,
  status: "shortlisted",
  score: 72,
  snapshot: {
    title: "Backend Engineer",
    company: "Acme Corp",
    apply_url: null,
    apply_email: "jobs@acme.example",
    source_name: "Invented feed",
    post_url: "https://news.example.com/item?id=1",
  },
  has_notes: false,
  has_draft: false,
  follow_up_on: null,
  created_at: AT,
  updated_at: AT,
  notes: null,
  email_draft: null,
  events: [{ from_status: null, to_status: "shortlisted", created_at: AT }],
  job: {
    id: ID,
    source_id: ID,
    title: "Backend Engineer",
    company: "Acme Corp",
    stack: ["Python"],
    seniority: null,
    remote_policy: "remote",
    salary_min: null,
    salary_max: null,
    salary_currency: null,
    salary_period: null,
    posted_at: null,
    apply_email: "jobs@acme.example",
    apply_url: "javascript:alert(1)",
    post_url: null,
  },
  ...changes,
});

const calls = () => fetchMock.mock.calls.map(([url, init]) => `${init?.method ?? "GET"} ${url}`);
const sent = (n: number) => JSON.parse(String(fetchMock.mock.calls[n]![1]?.body)) as unknown;
const button = (name: string) => screen.getByRole<HTMLButtonElement>("button", { name });
const click = (name: string) => fireEvent.click(button(name));
const field = (name: "Notes" | "Email draft") =>
  screen.getByRole<HTMLTextAreaElement>("textbox", { name });
const type = (name: "Notes" | "Email draft", value: string) =>
  fireEvent.change(field(name), { target: { value } });

async function open(changes: Partial<ApplicationDetail> = {}) {
  fetchMock.mockResolvedValueOnce(json(200, application(changes)));
  render(<ApplicationView id={ID} />);
  await screen.findByRole("heading", { name: "Backend Engineer" });
}

beforeEach(() => {
  router.replace.mockReset();
  router.push.mockReset();
  fetchMock.mockReset();
  writeText.mockReset();
  vi.stubGlobal("fetch", fetchMock);
  vi.stubGlobal("navigator", { clipboard: { writeText } });
});
afterEach(cleanup);

describe("one application", () => {
  it("shows the job, the history and only safe links", async () => {
    await open();

    expect(screen.getByText("Acme Corp · Remote · Match score 72")).toBeDefined();
    expect(screen.getByText(/Started tracking as Shortlisted/)).toBeDefined();
    expect(screen.getByRole("link", { name: "Email jobs@acme.example" })).toBeDefined();
    expect(screen.queryByRole("link", { name: /Apply on/ })).toBeNull();
    expect(calls()).toEqual([`GET /api/v1/applications/${ID}`]);
  });

  it("says when the application is not there", async () => {
    fetchMock.mockResolvedValueOnce(json(404, { code: "not_found" }));

    render(<ApplicationView id={ID} />);

    const link = await screen.findByRole("link", { name: "See your applications" });
    expect(link.getAttribute("href")).toBe("/applications");
  });

  it("changes the status and shows the new history", async () => {
    await open();
    fetchMock.mockResolvedValueOnce(
      json(
        200,
        application({
          status: "applied",
          events: [{ from_status: "shortlisted", to_status: "applied", created_at: AT }],
        }),
      ),
    );

    fireEvent.change(screen.getByRole("combobox", { name: "Status" }), {
      target: { value: "applied" },
    });

    expect(await screen.findByText(/Moved from Shortlisted to Applied/)).toBeDefined();
    expect(sent(1)).toEqual({ status: "applied" });
  });

  it("keeps unsaved notes when the status changes", async () => {
    await open();
    type("Notes", "call on Monday");
    fetchMock.mockResolvedValueOnce(json(200, application({ status: "applied" })));

    fireEvent.change(screen.getByRole("combobox", { name: "Status" }), {
      target: { value: "applied" },
    });

    await waitFor(() => expect(calls()).toHaveLength(2));
    expect(field("Notes").value).toBe("call on Monday");
  });

  it("stops tracking only after a confirmation", async () => {
    await open();
    click("Stop tracking");
    expect(calls()).toHaveLength(1);
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }));

    click("Yes, delete them");

    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/applications"));
    expect(calls()[1]).toBe(`DELETE /api/v1/applications/${ID}`);
  });
});

describe("the reminder", () => {
  const date = () => screen.getByLabelText<HTMLInputElement>("Follow up on");
  const pick = (value: string) => fireEvent.change(date(), { target: { value } });
  const day = dayFromToday(10);

  it("is saved on its own, only once a day was picked", async () => {
    await open();
    expect(date().value).toBe("");
    expect(button("Save date").disabled).toBe(true);
    expect(screen.queryByRole("button", { name: "Remove reminder" })).toBeNull();
    pick(day);
    expect(screen.getByText("Not saved yet.")).toBeDefined();
    fetchMock.mockResolvedValueOnce(json(200, application({ follow_up_on: day })));

    click("Save date");

    expect(await screen.findByText("Reminder saved.")).toBeDefined();
    expect(sent(1)).toEqual({ follow_up_on: day });
    expect(date().value).toBe(day);
    expect(button("Save date").disabled).toBe(true);
  });

  it("can be removed", async () => {
    await open({ follow_up_on: day });
    fetchMock.mockResolvedValueOnce(json(200, application()));

    click("Remove reminder");

    expect(await screen.findByText("Reminder removed.")).toBeDefined();
    expect(sent(1)).toEqual({ follow_up_on: null });
    expect(date().value).toBe("");
  });

  it("shows the date a status move sets", async () => {
    await open();
    fetchMock.mockResolvedValueOnce(
      json(200, application({ status: "applied", follow_up_on: day })),
    );

    fireEvent.change(screen.getByRole("combobox", { name: "Status" }), {
      target: { value: "applied" },
    });

    await waitFor(() => expect(date().value).toBe(day));
  });

  it("does not send a day that has passed", async () => {
    await open();
    pick(dayFromToday(-1));

    click("Save date");

    expect(calls()).toHaveLength(1);
  });

  it("keeps the picked day when saving fails", async () => {
    await open();
    pick(day);
    fetchMock.mockResolvedValueOnce(json(502, { code: "api_unavailable" }));

    click("Save date");

    expect((await screen.findByRole("alert")).textContent).toContain("not available");
    expect(date().value).toBe(day);
  });
});

describe("notes", () => {
  it("are saved alone, and only once they changed", async () => {
    await open();
    expect(button("Save notes").disabled).toBe(true);
    type("Notes", "call on Monday");
    fetchMock.mockResolvedValueOnce(json(200, application({ notes: "call on Monday" })));

    click("Save notes");

    expect(await screen.findByText("Saved your notes.")).toBeDefined();
    expect(sent(1)).toEqual({ notes: "call on Monday" });
    expect(button("Save notes").disabled).toBe(true);
  });

  it("stay in the editor when saving fails", async () => {
    await open();
    type("Notes", "call on Monday");
    fetchMock.mockResolvedValueOnce(json(422, { code: "invalid_input" }));

    click("Save notes");

    expect((await screen.findByRole("alert")).textContent).toBe("The notes could not be saved.");
    expect(field("Notes").value).toBe("call on Monday");
    expect(button("Save notes").disabled).toBe(false);
  });

  it("cannot be saved over the limit", async () => {
    await open();

    type("Notes", "x".repeat(5001));

    expect(button("Save notes").disabled).toBe(true);
    expect(screen.getByText("5001 of 5000 characters: too long to save")).toBeDefined();
  });
});

describe("the draft", () => {
  const draft = { subject: "Application: Backend Engineer", body: "Hello,\n\n[Your name]" };
  const text = "Subject: Application: Backend Engineer\n\nHello,\n\n[Your name]";

  it("is written into the editor and not saved by itself", async () => {
    await open();
    fetchMock.mockResolvedValueOnce(json(200, { ...draft, mailto: null }));

    click("Write a draft");

    await waitFor(() => expect(field("Email draft").value).toBe(text));
    expect(calls()[1]).toBe(`POST /api/v1/applications/${ID}/draft`);
    expect(calls()).toHaveLength(2);
    expect(button("Save draft").disabled).toBe(false);
  });

  it("asks for a name only when the draft has none", async () => {
    await open();
    fetchMock.mockResolvedValueOnce(json(200, { ...draft, mailto: null }));
    click("Write a draft");
    await screen.findByText("Draft written. Replace [Your name], then save it.");

    const signed = { ...draft, body: "Hello,\n\nAlex Example", mailto: null };
    fetchMock.mockResolvedValueOnce(json(200, signed));
    click("Write a draft");
    click("Yes, replace it");
    await screen.findByText("Draft written. Check it, then save it.");
  });

  it("asks before replacing text that is there", async () => {
    await open({ email_draft: "my own words" });

    click("Write a draft");
    click("Keep my text");

    expect(field("Email draft").value).toBe("my own words");
    expect(calls()).toHaveLength(1);

    fetchMock.mockResolvedValueOnce(json(200, { ...draft, mailto: null }));
    click("Write a draft");
    click("Yes, replace it");
    await waitFor(() => expect(field("Email draft").value).toBe(text));
  });

  it("is saved as one text", async () => {
    await open();
    type("Email draft", text);
    fetchMock.mockResolvedValueOnce(json(200, application({ email_draft: text })));

    click("Save draft");

    expect(await screen.findByText("Saved your draft.")).toBeDefined();
    expect(sent(1)).toEqual({ email_draft: text });
  });

  it("can be copied", async () => {
    await open({ email_draft: text });
    writeText.mockResolvedValueOnce();

    click("Copy");

    expect(await screen.findByText("Copied.")).toBeDefined();
    expect(writeText).toHaveBeenCalledWith(text);
  });

  it("says when copying is refused", async () => {
    await open({ email_draft: text });
    writeText.mockRejectedValueOnce(new Error("denied"));

    click("Copy");

    expect(await screen.findByText(/Copying did not work/)).toBeDefined();
  });

  it("opens in the mail program with the text as edited", async () => {
    await open({ email_draft: text });

    type("Email draft", "Subject: Hi\n\nEdited body");

    const link = screen.getByRole("link", { name: "Open in mail" });
    expect(link.getAttribute("href")).toBe(
      "mailto:jobs@acme.example?subject=Hi&body=Edited%20body",
    );
  });

  it("offers no mail link for a job without an apply email", async () => {
    const job = { ...application().job!, apply_email: null };
    await open({ email_draft: text, job });

    expect(screen.queryByRole("link", { name: "Open in mail" })).toBeNull();
  });
});

describe("did you apply?", () => {
  const applied = application({
    status: "applied",
    events: [
      { from_status: null, to_status: "shortlisted", created_at: AT },
      { from_status: "shortlisted", to_status: "applied", created_at: AT },
    ],
  });
  const question = () => screen.queryByRole("group", { name: "Did you apply? Backend Engineer" });

  it.each([
    ["the apply email", "Email jobs@acme.example"],
    ["the draft's mail link", "Open in mail"],
  ])("is asked after %s, and Yes updates the page and keeps unsaved notes", async (_, link) => {
    await open({ email_draft: "Subject: Hi\n\nBody" });
    type("Notes", "not saved yet");
    fetchMock
      .mockResolvedValueOnce(json(200, application()))
      .mockResolvedValueOnce(json(200, applied));

    fireEvent.click(screen.getByRole("link", { name: link }));
    click("Yes, I applied");

    expect(await screen.findByText(/Moved from Shortlisted to Applied/)).toBeDefined();
    expect(screen.getByRole<HTMLSelectElement>("combobox", { name: "Status" }).value).toBe(
      "applied",
    );
    expect(question()).toBeNull();
    expect(field("Notes").value).toBe("not saved yet");
    expect(sent(2)).toEqual({ status: "applied" });
  });

  it("is not asked once the job is applied to", async () => {
    await open({ status: "applied" });

    fireEvent.click(screen.getByRole("link", { name: "Email jobs@acme.example" }));

    expect(question()).toBeNull();
  });
});

describe("a deleted post", () => {
  const gone = {
    job: null,
    score: null,
    snapshot: {
      title: "Backend Engineer",
      company: "Acme Corp",
      apply_url: "https://example.com/apply",
      apply_email: "jobs@acme.example",
      source_name: "Invented feed",
    post_url: "https://news.example.com/item?id=1",
    },
  };

  it("shows the saved copy, says the post is gone, and keeps notes and history", async () => {
    await open({ ...gone, notes: "call on Monday" });

    expect(screen.getByText(/^Post deleted, from Invented feed\./)).toBeDefined();
    expect(screen.getByText("Acme Corp")).toBeDefined();
    expect(screen.getByRole("link", { name: "Email jobs@acme.example" })).toBeDefined();
    expect(screen.getByRole("link", { name: /Apply on/ })).toBeDefined();
    expect(screen.getByRole("link", { name: "View original post" }).getAttribute("href")).toBe(
      "https://news.example.com/item?id=1",
    );
    expect(field("Notes").value).toBe("call on Monday");
    expect(screen.getByText(/Started tracking as Shortlisted/)).toBeDefined();
  });

  it("opens the mail program with the saved address", async () => {
    await open({ ...gone, email_draft: "Subject: Hi\n\nBody" });

    const link = screen.getByRole("link", { name: "Open in mail" });
    expect(link.getAttribute("href")).toBe("mailto:jobs@acme.example?subject=Hi&body=Body");
  });

  it("does not claim the job stays when tracking stops", async () => {
    await open(gone);

    click("Stop tracking");

    expect(screen.getByRole("alert").textContent).not.toContain("The job stays");
  });
});

describe("leaving with unsaved text", () => {
  const held = () => {
    const event = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(event);
    return event.defaultPrevented;
  };

  it.each(["Notes", "Email draft"] as const)(
    "is warned about while the %s changed",
    async (name) => {
      await open();
      expect(held()).toBe(false);

      type(name, "not saved yet");
      expect(held()).toBe(true);

      type(name, "");
      expect(held()).toBe(false);
    },
  );

  it("is no longer warned about once saved", async () => {
    await open();
    type("Notes", "call on Monday");
    fetchMock.mockResolvedValueOnce(json(200, application({ notes: "call on Monday" })));

    click("Save notes");

    await screen.findByText("Saved your notes.");
    expect(held()).toBe(false);
  });

  it("is still warned about when saving failed", async () => {
    await open();
    type("Notes", "call on Monday");
    fetchMock.mockResolvedValueOnce(json(422, { code: "invalid_input" }));

    click("Save notes");

    await screen.findByRole("alert");
    expect(held()).toBe(true);
  });
});
