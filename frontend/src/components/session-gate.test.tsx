import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useEffect, useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { applyClicks, claimApplyClicks, rememberApplyClick } from "@/lib/apply-clicks";
import { useLeaveWarning } from "@/lib/unsaved";

import { SessionGate } from "./session-gate";

const router = { replace: vi.fn() }; // one object, as in Next.js: the effect depends on it
const where = { path: "/" };
vi.mock("next/navigation", () => ({ useRouter: () => router, usePathname: () => where.path }));

const fetchMock = vi.fn<typeof fetch>();
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
const signedIn = () => json(200, { id: "user-1", email: "a@example.com" });

beforeEach(() => {
  where.path = "/";
  router.replace.mockReset();
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(cleanup);

const open = () =>
  render(
    <SessionGate>
      <p>private page</p>
    </SessionGate>,
  );

describe("SessionGate", () => {
  it("shows the page only once the user is known", async () => {
    fetchMock.mockResolvedValue(signedIn());

    open();

    expect(screen.queryByText("private page")).toBeNull();
    expect(await screen.findByText("private page")).toBeDefined();
    expect(screen.getByText("a@example.com")).toBeDefined();
  });

  it("links the user's email to the account page, with a name that contains what is shown", async () => {
    fetchMock.mockResolvedValue(signedIn());

    open();
    const link = await screen.findByRole("link", { name: /^Account:\s*a@example\.com$/ });

    expect(link.getAttribute("href")).toBe("/account");
    expect(link.getAttribute("aria-label")).toBeNull(); // an aria-label would hide the shown text
    expect(link.getAttribute("aria-current")).toBeNull();
  });

  it("marks the account link as the current page on the account page", async () => {
    where.path = "/account";
    fetchMock.mockResolvedValue(signedIn());

    open();

    const link = await screen.findByRole("link", { name: /^Account:\s*a@example\.com$/ });
    expect(link.getAttribute("aria-current")).toBe("page");
    expect(screen.getByRole("link", { name: "Matches" }).getAttribute("aria-current")).toBeNull();
  });

  it.each([
    ["/", "Matches"],
    ["/jobs", "Jobs"],
    ["/applications/0b7c6f4e-2f7a-4d55-9d1e-3f2d9c6b8a10", "Applications"],
  ])("marks the tab of %s as the current page", async (path, tab) => {
    where.path = path;
    fetchMock.mockResolvedValue(signedIn());

    open();
    await screen.findByText("private page");

    const nav = screen.getByRole("navigation", { name: "Main" });
    const current = [...nav.querySelectorAll('[aria-current="page"]')].map((a) => a.textContent);
    expect(current).toEqual([tab]); // exactly one, so "/" does not light up on every page
  });

  it.each([
    ["not_signed_in", "/login"],
    ["session_ended", "/login?notice=session_ended"],
  ])("sends a 401 %s to %s", async (code, target) => {
    fetchMock.mockResolvedValue(json(401, { code }));

    open();

    await waitFor(() => expect(router.replace).toHaveBeenCalledWith(target));
    expect(screen.queryByText("private page")).toBeNull();
  });

  it("offers another try when the service is down, without signing out", async () => {
    fetchMock.mockResolvedValueOnce(json(502, { code: "api_unavailable" }));
    open();
    await screen.findByRole("alert");
    fetchMock.mockResolvedValue(signedIn());

    fireEvent.click(screen.getByRole("button", { name: "Try again" }));

    expect(await screen.findByText("private page")).toBeDefined();
    expect(router.replace).not.toHaveBeenCalled();
  });

  it.each([
    [() => new Response(null, { status: 204 }), "/login"],
    [() => json(502, { code: "not_revoked" }), "/login?notice=not_revoked"],
  ])("signs out", async (answer, target) => {
    fetchMock.mockResolvedValueOnce(signedIn()).mockResolvedValueOnce(answer());
    open();

    fireEvent.click(await screen.findByRole("button", { name: "Sign out" }));

    await waitFor(() => expect(router.replace).toHaveBeenCalledWith(target));
    expect(fetchMock.mock.calls[1]).toEqual(["/api/auth/logout", { method: "POST" }]);
  });

  it("does not claim to be signed out when the request failed", async () => {
    fetchMock.mockResolvedValueOnce(signedIn()).mockRejectedValueOnce(new TypeError("offline"));
    open();

    fireEvent.click(await screen.findByRole("button", { name: "Sign out" }));

    expect((await screen.findByRole("alert")).textContent).toContain("did not work");
    expect(router.replace).not.toHaveBeenCalled();
  });
});

describe("the remembered apply clicks", () => {
  const remember = (owner: string) => {
    claimApplyClicks(owner);
    rememberApplyClick({ kind: "job", id: "job-1", title: "Backend Engineer" });
  };

  it("are kept for the same account and dropped for another one", async () => {
    remember("user-1");
    fetchMock.mockImplementation(() => Promise.resolve(signedIn()));
    open();
    await screen.findByText("private page");
    expect(applyClicks()).toHaveLength(1);
    cleanup();

    remember("user-2");
    open();
    await screen.findByText("private page");
    expect(applyClicks()).toEqual([]);
  });

  it.each([
    [204, 0],
    [500, 1], // still signed in
  ])("after a sign-out answered with %i, %i are left", async (status, left) => {
    remember("user-1");
    fetchMock
      .mockResolvedValueOnce(signedIn())
      .mockResolvedValueOnce(status === 204 ? new Response(null, { status }) : json(status, {}));
    open();

    fireEvent.click(await screen.findByRole("button", { name: "Sign out" }));

    if (left) await screen.findByRole("alert");
    else await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/login"));
    expect(applyClicks()).toHaveLength(left);
  });
});

describe("signing out with unsaved text", () => {
  function Editor() {
    useLeaveWarning(true);
    // Said by an effect that runs after the warning's own, so the text means the warning is on.
    const [ready, setReady] = useState(false);
    useEffect(() => setReady(true), []);
    return <p>{ready ? "warning on" : "editor"}</p>;
  }

  async function openAndSignOut(answer: boolean) {
    const confirm = vi.fn(() => answer);
    vi.stubGlobal("confirm", confirm);
    fetchMock
      .mockResolvedValueOnce(signedIn())
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    render(
      <SessionGate>
        <Editor />
      </SessionGate>,
    );
    await screen.findByText("warning on");
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    return confirm;
  }

  it("stays signed in when the user does not want to lose it", async () => {
    const confirm = await openAndSignOut(false);

    expect(confirm).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledTimes(1); // no sign-out request
    expect(router.replace).not.toHaveBeenCalled();
  });

  it("signs out when the user agrees", async () => {
    await openAndSignOut(true);

    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/login"));
  });
});
