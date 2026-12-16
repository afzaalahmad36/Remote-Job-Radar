"use client";

import Link from "next/link";
import { type FormEvent, useState } from "react";

import { errorCode, messageFor, UNAVAILABLE } from "@/lib/messages";

import { AuthShell } from "./ui/auth-shell";
import { button, field, textLink } from "./ui/styles";

export function ForgotPasswordForm() {
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const email = new FormData(event.currentTarget).get("email");
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/auth/forgot-password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email }),
      });
      if (response.ok) setSent(true);
      else setError(messageFor(await errorCode(response)));
    } catch {
      setError(UNAVAILABLE);
    }
    setBusy(false);
  }

  return (
    <AuthShell title="Forgot your password?" intro="We email you a link to choose a new one.">
      {sent ? (
        <p role="status" className="mt-4 rounded-xl bg-amber-50 px-4 py-3 text-amber-900">
          If an account exists for that address, we sent a link. It works for 1 hour.
        </p>
      ) : (
        <form method="post" onSubmit={submit} className="mt-6 space-y-4">
          <label className="block text-sm font-medium">
            Email
            <input className={field} type="email" name="email" autoComplete="email" required />
          </label>
          {error && (
            <p role="alert" className="rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-800">
              {error}
            </p>
          )}
          <button type="submit" disabled={busy} className={`${button.primary} w-full`}>
            Send the link
          </button>
        </form>
      )}
      <p className="mt-6 text-center text-sm">
        <Link className={textLink} href="/login">
          Back to sign in
        </Link>
      </p>
    </AuthShell>
  );
}
