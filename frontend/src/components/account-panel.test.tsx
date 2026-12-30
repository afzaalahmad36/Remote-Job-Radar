import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { applyClicks, rememberApplyClick } from "@/lib/apply-clicks";
import { UNAVAILABLE } from "@/lib/messages";

import { AccountPanel } from "./account-panel";

const router = { replace: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const fetchMock = vi.fn<typeof fetch>();
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
const USER = { id: "3f2b8c1e-9a4d-4e6f-8b2a-1c5d7e9f0a3b", email: "Ann@Example.com" };

const field = (label: string | RegExp) => screen.getByLabelText(label) as HTMLInputElement;
const type = (label: string | RegExp, value: string) =>
  fireEvent.change(field(label), { target: { value } });
const button = (name: string | RegExp) => screen.getByRole("button", { name }) as HTMLButtonElement;

async function open() {
  fetchMock.mockResolvedValueOnce(json(200, USER));
  render(<AccountPanel />);
  await screen.findByText("Change password", { selector: "h2" });
}
/** The calls after the one that loaded the user. */
const calls = () => fetchMock.mock.calls.slice(1);
const body = (n = 0) => JSON.parse(String(calls()[n]![1]!.body)) as Record<string, string>;

function fillPasswords(current = "old-password-1", next = "new-password-2", again = next) {
  type("Current password", current);
  type("New password", next);
  type("New password again", again);
}
const submitPassword = () => fireEvent.click(button("Change password"));

beforeEach(() => {
  router.replace.mockReset();
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(cleanup);

describe("loading", () => {
  it("shows who is signed in and both sections", async () => {
    await open();

    expect(screen.getByText("Ann@Example.com", { selector: "strong" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Delete account" })).toBeTruthy();
  });

  it("goes to sign-in when there is no session", async () => {
    fetchMock.mockResolvedValueOnce(json(401, { code: "session_ended" }));
    render(<AccountPanel />);

    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/login?notice=session_ended"));
  });

  it("says so, and can try again, when the user cannot be loaded", async () => {
    fetchMock.mockResolvedValueOnce(json(502, { code: "api_unavailable" }));
    render(<AccountPanel />);
    await screen.findByRole("alert");

    fetchMock.mockResolvedValueOnce(json(200, USER));
    fireEvent.click(button("Try again"));

    await screen.findByText("Change password", { selector: "h2" });
  });
});

describe("change password", () => {
  it("files the new password under the account for a password manager", async () => {
    await open();

    const hidden = document.querySelector<HTMLInputElement>('input[autocomplete="username"]');
    expect(hidden?.value).toBe("Ann@Example.com");
    expect(hidden?.getAttribute("aria-hidden")).toBe("true");
  });

  it("asks the browser for the right kind of password fields", async () => {
    await open();

    expect(field("Current password").autocomplete).toBe("current-password");
    expect(field("New password").autocomplete).toBe("new-password");
    expect(field("New password").minLength).toBe(8);
    expect(field("New password").maxLength).toBe(128);
  });

  it("sends nothing when the two new passwords differ", async () => {
    await open();
    fillPasswords("old-password-1", "new-password-2", "new-password-3");

    submitPassword();

    expect((await screen.findByRole("alert")).textContent).toBe(
      "The two new passwords are not the same.",
    );
    expect(calls()).toHaveLength(0);
  });

  it("sends the two passwords and signs out when it worked", async () => {
    await open();
    fillPasswords();
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }));

    submitPassword();

    await waitFor(() =>
      expect(router.replace).toHaveBeenCalledWith("/login?notice=password_changed"),
    );
    expect(calls()[0]![0]).toBe("/api/account/password");
    expect(calls()[0]![1]!.method).toBe("POST");
    expect(body()).toEqual({ current_password: "old-password-1", new_password: "new-password-2" });
    expect(button("Change password").disabled).toBe(true); // busy until the next page shows
  });

  it.each([
    ["wrong_password", 403, "That password is not correct."],
    ["password_unchanged", 422, "Choose a password that is different from the current one."],
    ["invalid_password", 422, "The new password needs 8 to 128 characters."],
    ["rate_limited", 429, "Too many attempts. Wait a few minutes and try again."],
  ])("explains %s and lets the user try again", async (code, status, words) => {
    await open();
    fillPasswords();
    fetchMock.mockResolvedValueOnce(json(status, { code }));

    submitPassword();

    expect((await screen.findByRole("alert")).textContent).toBe(words);
    expect(router.replace).not.toHaveBeenCalled();
    expect(button("Change password").disabled).toBe(false);
    expect(field("Current password").value).toBe("old-password-1"); // typed text is kept
  });

  it("points the alert at the field it belongs to", async () => {
    await open();
    fillPasswords();
    fetchMock.mockResolvedValueOnce(json(403, { code: "wrong_password" }));

    submitPassword();
    const alert = await screen.findByRole("alert");

    expect(field("New password again").getAttribute("aria-describedby")).toBe(alert.id);
  });

  it("goes to sign-in when the session had already ended, and says it did not change anything", async () => {
    await open();
    fillPasswords();
    fetchMock.mockResolvedValueOnce(json(401, { code: "session_ended" }));

    submitPassword();

    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/login?notice=session_ended"));
  });

  it("says the service is not available when there is no answer or one it cannot read", async () => {
    await open();
    fillPasswords();
    fetchMock.mockRejectedValueOnce(new TypeError("network"));

    submitPassword();

    expect((await screen.findByRole("alert")).textContent).toBe(UNAVAILABLE);
    expect(router.replace).not.toHaveBeenCalled();
  });
});

describe("delete account", () => {
  const openForm = () => fireEvent.click(button("Delete my account…"));
  const confirmButton = () => button("Delete my account for good");

  it("shows what is lost, and no password field, until the user asks", async () => {
    await open();

    expect(screen.getByText(/cannot be undone/)).toBeTruthy();
    expect(screen.queryByLabelText("Your password")).toBeNull();
    expect(screen.queryByRole("button", { name: "Delete my account for good" })).toBeNull();
  });

  it("opens with the confirmation field ready", async () => {
    await open();

    openForm();

    expect(document.activeElement).toBe(field(/Type your email address/));
  });

  it("stays disabled until the email is typed, in any case and with spaces around it", async () => {
    await open();
    openForm();

    expect(confirmButton().disabled).toBe(true);
    type(/Type your email/, "ann@example.co");
    expect(confirmButton().disabled).toBe(true);
    type(/Type your email/, "  ann@EXAMPLE.com ");
    expect(confirmButton().disabled).toBe(false);
  });

  it("sends only the password, and goes to sign-in when it worked", async () => {
    rememberApplyClick({ kind: "job", id: "job-1", title: "Backend Engineer" });
    await open();
    openForm();
    type(/Type your email/, "ann@example.com");
    type("Your password", "old-password-1");
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }));

    fireEvent.click(confirmButton());

    await waitFor(() =>
      expect(router.replace).toHaveBeenCalledWith("/login?notice=account_deleted"),
    );
    expect(applyClicks()).toEqual([]); // nothing of the account stays in the browser
    expect(calls()[0]![0]).toBe("/api/account");
    expect(calls()[0]![1]!.method).toBe("DELETE");
    expect(body()).toEqual({ password: "old-password-1" }); // the typed email never leaves the page
  });

  it("does not send anything while the email does not match", async () => {
    await open();
    openForm();
    type("Your password", "old-password-1");
    type(/Type your email/, "someone@else.com");

    fireEvent.submit(field("Your password").closest("form")!); // as Enter would, bypassing the button

    expect(calls()).toHaveLength(0);
  });

  it("says when the password was wrong and deletes nothing", async () => {
    await open();
    openForm();
    type(/Type your email/, "ann@example.com");
    type("Your password", "wrong");
    fetchMock.mockResolvedValueOnce(json(403, { code: "wrong_password" }));

    fireEvent.click(confirmButton());

    expect((await screen.findByRole("alert")).textContent).toBe("That password is not correct.");
    expect(router.replace).not.toHaveBeenCalled();
    expect(confirmButton().disabled).toBe(false);
  });

  it("closes again on Cancel and forgets what was typed", async () => {
    await open();
    openForm();
    type(/Type your email/, "ann@example.com");

    fireEvent.click(button("Cancel"));
    openForm();

    expect(field(/Type your email/).value).toBe("");
    expect(confirmButton().disabled).toBe(true);
  });
});
