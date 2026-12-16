import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AuthForm } from "./auth-form";
import { ForgotPasswordForm } from "./forgot-password-form";
import { ResetPasswordForm } from "./reset-password-form";
import { VerifyEmail } from "./verify-email";

const replace = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace }) }));

const fetchMock = vi.fn<typeof fetch>();
const TOKEN = "0123abcd.4567ef";
const EMAIL = "a@example.com";
const answer = (status: number, code?: string) =>
  new Response(status === 204 ? null : JSON.stringify({ code }), { status });

beforeEach(() => {
  replace.mockReset();
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
  window.history.replaceState(null, "", "/");
});
afterEach(cleanup);

const openLink = (path: string, hash = `#token=${TOKEN}`) =>
  window.history.replaceState(null, "", `${path}${hash}`);
const type = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const sent = (call = 0) => {
  const [url, init] = fetchMock.mock.calls[call]!;
  return [url, JSON.parse(String(init?.body))];
};
const alertText = async () => (await screen.findByRole("alert")).textContent;

describe("the confirmation page", () => {
  it("takes the token out of the address and waits for a click", async () => {
    openLink("/verify");
    fetchMock.mockResolvedValue(answer(204));

    render(
      <StrictMode>
        <VerifyEmail />
      </StrictMode>,
    );

    await screen.findByRole("button", { name: "Confirm my email" });
    expect(window.location.href).not.toContain(TOKEN);
    expect(window.location.hash).toBe("");
    expect(fetchMock).not.toHaveBeenCalled(); // a mail scanner opening the link uses up nothing

    click("Confirm my email");

    expect((await screen.findByRole("status")).textContent).toContain("confirmed");
    expect(sent()).toEqual(["/api/auth/verify", { token: TOKEN }]);
  });

  it("says a used or expired link does not work", async () => {
    openLink("/verify");
    fetchMock.mockResolvedValue(answer(400, "invalid_token"));
    render(<VerifyEmail />);

    fireEvent.click(await screen.findByRole("button", { name: "Confirm my email" }));

    expect(await alertText()).toContain("This link does not work");
    expect(screen.queryByRole("button", { name: "Confirm my email" })).toBeNull();
  });

  it("keeps the button after a passing failure", async () => {
    openLink("/verify");
    fetchMock.mockResolvedValue(answer(502, "api_unavailable"));
    render(<VerifyEmail />);

    fireEvent.click(await screen.findByRole("button", { name: "Confirm my email" }));

    expect(await alertText()).toContain("not available");
    expect(screen.getByRole("button", { name: "Confirm my email" })).toHaveProperty(
      "disabled",
      false,
    );
  });

  it("says so at once when the address holds no token", async () => {
    openLink("/verify", "");
    render(<VerifyEmail />);

    expect(await alertText()).toContain("This link does not work");
    expect(screen.queryByRole("button")).toBeNull();
  });
});

describe("the reset page", () => {
  async function fill(password: string, again = password) {
    await screen.findByLabelText("New password");
    type("New password", password);
    type("New password again", again);
    click("Change password");
  }

  it("sends the token in the body only, then goes to sign-in", async () => {
    openLink("/reset-password");
    fetchMock.mockResolvedValue(answer(204));
    render(<ResetPasswordForm />);

    await fill("a-new-passphrase");

    await waitFor(() => expect(replace).toHaveBeenCalledWith("/login?notice=password_reset"));
    expect(sent()).toEqual([
      "/api/auth/reset-password",
      { token: TOKEN, new_password: "a-new-passphrase" },
    ]);
    expect(window.location.href).not.toContain(TOKEN);
  });

  it("never sends two different passwords", async () => {
    openLink("/reset-password");
    render(<ResetPasswordForm />);

    await fill("a-new-passphrase", "a-new-passphrasf");

    expect(await alertText()).toContain("not the same");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("offers a new link for a dead one", async () => {
    openLink("/reset-password");
    fetchMock.mockResolvedValue(answer(400, "invalid_token"));
    render(<ResetPasswordForm />);

    await fill("a-new-passphrase");

    expect((await screen.findByRole("link", { name: "Get a new link" })).getAttribute("href")).toBe(
      "/forgot-password",
    );
    expect(screen.queryByLabelText("New password")).toBeNull();
  });

  it("offers a new link when there is no token", async () => {
    openLink("/reset-password", "");
    render(<ResetPasswordForm />);

    expect(await screen.findByRole("link", { name: "Get a new link" })).toBeTruthy();
  });
});

describe("forgot password", () => {
  it("answers the same way for any address, without repeating it", async () => {
    fetchMock.mockResolvedValue(answer(202));
    render(<ForgotPasswordForm />);

    type("Email", EMAIL);
    click("Send the link");

    const status = await screen.findByRole("status");
    expect(status.textContent).toContain("If an account exists");
    expect(status.textContent).not.toContain(EMAIL);
    expect(sent()).toEqual(["/api/auth/forgot-password", { email: EMAIL }]);
  });

  it.each([
    [503, "email_unavailable", "not set up"],
    [429, "email_rate_limited", "Wait up to an hour"],
  ])("explains a %i", async (status, code, words) => {
    fetchMock.mockResolvedValue(answer(status, code));
    render(<ForgotPasswordForm />);

    type("Email", EMAIL);
    click("Send the link");

    expect(await alertText()).toContain(words);
  });
});

describe("sign-up and sign-in with email set up", () => {
  function submit(button: string) {
    type("Email", EMAIL);
    type("Password", "long-enough");
    click(button);
  }

  it("shows 'check your email' after sign-up, with a way to send it again", async () => {
    fetchMock.mockResolvedValue(answer(202));
    render(<AuthForm mode="register" />);

    submit("Create account");

    expect(await screen.findByRole("heading", { name: "Check your email" })).toBeTruthy();
    expect(screen.queryByLabelText("Password")).toBeNull();
    expect(replace).not.toHaveBeenCalled();

    click("Send it again");

    expect((await screen.findByRole("status")).textContent).toContain("new link");
    expect(sent(1)).toEqual(["/api/auth/resend-verification", { email: EMAIL }]);
  });

  it("offers to send the link again to an unconfirmed address", async () => {
    fetchMock.mockResolvedValueOnce(answer(403, "email_not_verified"));
    fetchMock.mockResolvedValueOnce(answer(429, "email_rate_limited"));
    render(<AuthForm mode="login" />);

    submit("Sign in");
    expect(await alertText()).toContain("Confirm your email first");
    click("Send it again");

    await waitFor(() => expect(screen.getAllByRole("alert")).toHaveLength(2));
    expect(sent(1)).toEqual(["/api/auth/resend-verification", { email: EMAIL }]);
  });

  it("offers nothing to resend after a wrong password, and links to the reset page", async () => {
    fetchMock.mockResolvedValue(answer(401, "invalid_credentials"));
    render(<AuthForm mode="login" />);

    submit("Sign in");
    await alertText();

    expect(screen.queryByRole("button", { name: "Send it again" })).toBeNull();
    expect(screen.getByRole("link", { name: "Forgot password?" }).getAttribute("href")).toBe(
      "/forgot-password",
    );
  });
});
