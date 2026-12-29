// All jobs here are invented.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { ApplicationStatus } from "@/lib/applications";

import { JobActions } from "./job-actions";

const router = { replace: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const fetchMock = vi.fn<typeof fetch>();
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
const JOB = "3f2b8c1e-9a4d-4e6f-8b2a-1c5d7e9f0a3b";
const APP = "9a4d4e6f-3f2b-4c1e-8b2a-1c5d7e9f0a3b";
const QUESTION = "Did you apply? Backend Engineer";

const job = {
  id: JOB,
  apply_url: "https://example.com/apply",
  apply_email: null,
  post_url: "https://news.example.com/item?id=1",
};

const show = (status: ApplicationStatus | null = null) =>
  render(
    <JobActions
      job={job}
      title="Backend Engineer"
      applicationId={status && APP}
      status={status}
    />,
  );
const applyLink = () => screen.getByRole("link", { name: "Apply on example.com" });
const question = () => screen.queryByRole("group", { name: QUESTION });
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const calls = () =>
  fetchMock.mock.calls.map(([url, init]) => [
    `${init?.method ?? "GET"} ${url}`,
    init?.body ? JSON.parse(String(init.body)) : null,
  ]);

/** Opens the apply link as a person does: it takes the focus, then the click. */
function openLink() {
  applyLink().focus();
  fireEvent.click(applyLink());
}

beforeEach(() => {
  router.replace.mockReset();
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(cleanup);

describe("Did you apply?", () => {
  it("is asked only after the apply link was opened, and opening it saves nothing", () => {
    show();
    expect(question()).toBeNull();

    openLink();

    expect(question()).not.toBeNull();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("Yes starts tracking an untracked job as Applied", async () => {
    fetchMock.mockResolvedValueOnce(json(201, { id: APP, status: "applied" }));
    show();
    openLink();

    press("Yes, I applied");

    const pill = await screen.findByRole("link", { name: /^Tracked: Applied/ });
    expect(pill.getAttribute("href")).toBe(`/applications/${APP}`);
    expect(question()).toBeNull();
    expect(calls()).toEqual([["POST /api/v1/applications", { job_id: JOB, status: "applied" }]]);
  });

  it("Yes moves a shortlisted job to Applied", async () => {
    fetchMock
      .mockResolvedValueOnce(json(200, { id: APP, status: "shortlisted" }))
      .mockResolvedValueOnce(json(200, { id: APP, status: "applied" }));
    show("shortlisted");
    openLink();

    press("Yes, I applied");

    await screen.findByRole("link", { name: /^Tracked: Applied/ });
    expect(calls()).toEqual([
      [`GET /api/v1/applications/${APP}`, null],
      [`PATCH /api/v1/applications/${APP}`, { status: "applied" }],
    ]);
  });

  it("Yes never moves a job back that went further in another tab", async () => {
    fetchMock.mockResolvedValueOnce(json(200, { id: APP, status: "interview" }));
    show("shortlisted");
    openLink();

    press("Yes, I applied");

    await screen.findByRole("link", { name: /^Tracked: Interview/ });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("moves the job tracked a moment ago on the same card", async () => {
    fetchMock
      .mockResolvedValueOnce(json(201, { id: APP, status: "shortlisted" }))
      .mockResolvedValueOnce(json(200, { id: APP, status: "shortlisted" }))
      .mockResolvedValueOnce(json(200, { id: APP, status: "applied" }));
    show();
    press("Track Backend Engineer");
    await screen.findByRole("link", { name: /^Tracked: Shortlisted/ });
    openLink();

    press("Yes, I applied");

    await screen.findByRole("link", { name: /^Tracked: Applied/ });
    expect(calls().at(-1)![0]).toBe(`PATCH /api/v1/applications/${APP}`);
  });

  it("Not yet saves nothing, returns the focus, and the next click asks again", () => {
    show();
    openLink();
    screen.getByRole("button", { name: "Not yet" }).focus();

    press("Not yet");

    expect(question()).toBeNull();
    expect(fetchMock).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(applyLink());
    openLink();
    expect(question()).not.toBeNull();
  });

  it.each(["applied", "replied", "interview", "offer", "rejected"] as const)(
    "is not asked for a job that is %s",
    (status) => {
      show(status);

      openLink();

      expect(question()).toBeNull();
    },
  );

  it.each([
    [502, { code: "api_unavailable" }, "The service is not available right now. Try again shortly."],
    [404, { code: "not_found" }, "This job is no longer there."],
    [409, { code: "quota_exceeded", message: "Limit of 1000." }, "Limit of 1000."],
  ])("says so after a %i and claims nothing", async (status, body, text) => {
    fetchMock.mockResolvedValueOnce(json(status, body));
    show();
    openLink();

    press("Yes, I applied");

    expect((await screen.findByRole("alert")).textContent).toBe(text);
    expect(screen.queryByRole("link", { name: /^Tracked/ })).toBeNull();
    const yes = screen.getByRole("button", { name: "Yes, I applied" });
    expect(yes.hasAttribute("disabled")).toBe(false);
  });

  it("points to the board when the job turns out to be tracked already", async () => {
    fetchMock.mockResolvedValueOnce(json(409, { code: "conflict" }));
    show();
    openLink();

    press("Yes, I applied");

    const board = await screen.findByRole("link", { name: "your applications board" });
    expect(board.getAttribute("href")).toBe("/applications");
  });

  it("sends a lost session to sign in", async () => {
    fetchMock.mockResolvedValueOnce(json(401, { code: "session_ended" }));
    show();
    openLink();

    press("Yes, I applied");

    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/login?notice=session_ended"));
  });
});
