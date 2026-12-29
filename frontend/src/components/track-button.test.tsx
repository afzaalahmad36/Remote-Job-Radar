import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { type ComponentProps, useState } from "react";

import type { Tracked } from "@/lib/applications";

import { TrackButton } from "./track-button";

const router = { replace: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const fetchMock = vi.fn<typeof fetch>();
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
const JOB = "3f2b8c1e-9a4d-4e6f-8b2a-1c5d7e9f0a3b";
const APP = "9a4d4e6f-3f2b-4c1e-8b2a-1c5d7e9f0a3b";

const press = () => fireEvent.click(screen.getByRole("button", { name: "Track Backend Engineer" }));
const link = () => screen.findByRole("link");

beforeEach(() => {
  router.replace.mockReset();
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(cleanup);

/** Holds the state a card holds. */
function Holder({ start }: { start: ComponentProps<typeof TrackButton>["tracked"] }) {
  const [tracked, setTracked] = useState<Tracked | null>(start);
  return (
    <TrackButton jobId={JOB} title="Backend Engineer" tracked={tracked} onTracked={setTracked} />
  );
}
const show = (start: Tracked | null = null) => render(<Holder start={start} />);

describe("TrackButton", () => {
  it("tracks the job and then links to the application", async () => {
    fetchMock.mockResolvedValueOnce(json(201, { id: APP, status: "shortlisted" }));
    show();

    press();

    expect((await link()).getAttribute("href")).toBe(`/applications/${APP}`);
    expect((await link()).textContent).toContain("Tracked: Shortlisted");
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(`${init?.method} ${url}`).toBe("POST /api/v1/applications");
    expect(JSON.parse(String(init?.body))).toEqual({ job_id: JOB });
  });

  it("shows where a tracked job stands, without a button", () => {
    show({ id: APP, status: "interview" });

    expect(screen.getByRole("link").textContent).toContain("Tracked: Interview");
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("points to the board when the job turns out to be tracked already", async () => {
    fetchMock.mockResolvedValueOnce(json(409, { code: "conflict" }));
    show();

    press();

    expect((await link()).getAttribute("href")).toBe("/applications");
  });

  it("says the limit is reached, in the API's words, and does not claim the job is tracked", async () => {
    const words = "You have reached the limit of 1000 tracked jobs. Delete one to add another.";
    fetchMock.mockResolvedValueOnce(json(409, { code: "quota_exceeded", message: words }));
    show();

    press();

    expect((await screen.findByRole("alert")).textContent).toBe(words);
    expect(screen.queryByText("You already track this job")).toBeNull();
    expect(screen.getByRole("button").hasAttribute("disabled")).toBe(false);
  });

  it("has words of its own when a limit arrives without the API's sentence", async () => {
    fetchMock.mockResolvedValueOnce(json(409, { code: "quota_exceeded" }));
    show();

    press();

    expect((await screen.findByRole("alert")).textContent).toBe(
      "You have reached a limit on your account. Delete one to add another.",
    );
  });

  it.each([
    [404, "not_found", "This job is no longer there."],
    [502, "api_unavailable", "The service is not available right now. Try again shortly."],
  ])("says so after a %i and lets the user try again", async (status, code, text) => {
    fetchMock.mockResolvedValueOnce(json(status, { code }));
    show();

    press();

    expect((await screen.findByRole("alert")).textContent).toBe(text);
    expect(screen.getByRole("button").hasAttribute("disabled")).toBe(false);
  });

  it("sends a lost session to sign in", async () => {
    fetchMock.mockResolvedValueOnce(json(401, { code: "session_ended" }));
    show();

    press();

    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/login?notice=session_ended"));
  });
});
