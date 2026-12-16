"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { errorCode, messageFor, UNAVAILABLE } from "@/lib/messages";

import { ResendLink } from "./resend-link";
import { AuthShell } from "./ui/auth-shell";
import { button, field, textLink } from "./ui/styles";

const TEXTS = {
  login: {
    title: "Sign in",
    intro: "Welcome back. Your matches are waiting.",
    submit: "Sign in",
    other: { href: "/register", text: "Create an account" },
  },
  register: {
    title: "Create an account",
    intro: "Upload your CV and see remote jobs ranked against it.",
    submit: "Create account",
    other: { href: "/login", text: "I already have an account" },
  },
} as const;

type AuthFormProps = {
  mode: keyof typeof TEXTS;
  notice?: string;
  canRegister?: boolean; // false hides the "Create an account" link on the sign-in page
};

export function AuthForm({ mode, notice, canRegister = true }: AuthFormProps) {
  const router = useRouter();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [sentTo, setSentTo] = useState(""); // set once sign-up waits for the address to be confirmed
  const [unconfirmed, setUnconfirmed] = useState(""); // sign-in refused: this address is not yet
  const texts = TEXTS[mode];

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    setUnconfirmed("");
    const email = String(form.get("email"));
    try {
      const response = await fetch(`/api/auth/${mode}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password: form.get("password") }),
      });
      if (response.status === 202) {
        setSentTo(email);
        return;
      }
      if (response.ok) {
        router.replace("/");
        return; // stay "busy" until the next page shows
      }
      const code = await errorCode(response);
      if (code === "email_not_verified") setUnconfirmed(email);
      setError(messageFor(code));
    } catch {
      setError(UNAVAILABLE);
    }
    setBusy(false);
  }

  if (sentTo) {
    return (
      <AuthShell title="Check your email" intro={`We sent a message to ${sentTo}.`}>
        <p className="mt-4 text-sm">
          Follow the link in it to continue. If it does not arrive, look in your spam folder.
        </p>
        <ResendLink email={sentTo} />
        <p className="mt-6 text-center text-sm">
          <Link className={textLink} href="/login">
            Back to sign in
          </Link>
        </p>
      </AuthShell>
    );
  }

  return (
    <AuthShell title={texts.title} intro={texts.intro}>
      {notice && (
        <p role="status" className="mt-4 rounded-xl bg-amber-50 px-4 py-3 text-amber-900">
          {notice}
        </p>
      )}
      {/* method="post": before the script has loaded, the browser must not put the password
          into the address bar. */}
      <form method="post" onSubmit={submit} className="mt-6 space-y-4">
        <label className="block text-sm font-medium">
          Email
          <input className={field} type="email" name="email" autoComplete="email" required />
        </label>
        <label className="block text-sm font-medium">
          Password
          <input
            className={field}
            type="password"
            name="password"
            autoComplete={mode === "login" ? "current-password" : "new-password"}
            minLength={mode === "register" ? 8 : undefined}
            maxLength={128}
            required
          />
        </label>
        {error && (
          <p role="alert" className="rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-800">
            {error}
          </p>
        )}
        <button
          type="submit"
          disabled={busy}
          className={`${button.primary} w-full`}
        >
          {texts.submit}
        </button>
      </form>
      {unconfirmed && <ResendLink key={unconfirmed} email={unconfirmed} />}
      {mode === "login" && (
        <p className="mt-4 text-center text-sm">
          <Link className={textLink} href="/forgot-password">
            Forgot password?
          </Link>
        </p>
      )}
      {(mode === "register" || canRegister) && (
        <p className="mt-6 text-center text-sm">
          <Link className={textLink} href={texts.other.href}>
            {texts.other.text}
          </Link>
        </p>
      )}
    </AuthShell>
  );
}
