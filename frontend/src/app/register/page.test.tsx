import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import LoginPage from "../login/page";
import RegisterPage from "./page";

vi.mock("next/navigation", () => ({ useRouter: () => ({ replace: vi.fn() }) }));

afterEach(() => {
  cleanup();
  vi.unstubAllEnvs();
});

const signUpLink = () =>
  screen.queryByRole("link", { name: "Create an account" });

describe("sign-up pages", () => {
  it("are open when REGISTRATION_ENABLED is not set", async () => {
    render(<RegisterPage />);
    expect(screen.getByRole("button", { name: "Create account" })).toBeTruthy();
    cleanup();

    render(await LoginPage({ searchParams: Promise.resolve({}) }));
    expect(signUpLink()).not.toBeNull();
  });

  it("are closed with a plain message, and the sign-in page drops the link", async () => {
    vi.stubEnv("REGISTRATION_ENABLED", "false");

    render(<RegisterPage />);
    expect(
      screen.getByRole("heading", { name: "Sign-up is closed" }),
    ).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Create account" })).toBeNull();
    expect(screen.queryByLabelText("Password")).toBeNull();
    cleanup();

    render(await LoginPage({ searchParams: Promise.resolve({}) }));
    expect(screen.getByRole("button", { name: "Sign in" })).toBeTruthy();
    expect(signUpLink()).toBeNull();
  });
});
