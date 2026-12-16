"use client";

import Link from "next/link";
import { useState } from "react";

import { useLinkToken } from "@/lib/link-token";
import { errorCode, messageFor, UNAVAILABLE } from "@/lib/messages";

import { AuthShell } from "./ui/auth-shell";
import { button, textLink } from "./ui/styles";

export function VerifyEmail() {
  const token = useLinkToken();
  return <ConfirmCard key={token ?? ""} token={token} />;
}

/** A button, not an automatic call: mail scanners open links, and must not use one up. */
function ConfirmCard({ token }: { token: string | null | undefined }) {
  const [busy, setBusy] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [dead, setDead] = useState(false);
  const [error, setError] = useState("");

  async function confirm() {
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/auth/verify", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token }),
      });
      if (response.ok) {
        setConfirmed(true);
        return;
      }
      const code = await errorCode(response);
      if (code === "invalid_token") setDead(true);
      else setError(messageFor(code));
    } catch {
      setError(UNAVAILABLE);
    }
    setBusy(false);
  }

  const broken = token === null || dead;
  return (
    <AuthShell title="Confirm your email" intro="One click finishes your sign-up.">
      {confirmed && (
        <p role="status" className="mt-4 rounded-xl bg-amber-50 px-4 py-3 text-amber-900">
          Your email is confirmed. You can sign in now.
        </p>
      )}
      {broken && (
        <p role="alert" className="mt-4 rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {messageFor("invalid_token")} Sign in to get a new one.
        </p>
      )}
      {error && (
        <p role="alert" className="mt-4 rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {error}
        </p>
      )}
      {!broken && !confirmed && token && (
        <button
          type="button"
          onClick={confirm}
          disabled={busy}
          className={`${button.primary} mt-6 w-full`}
        >
          Confirm my email
        </button>
      )}
      <p className="mt-6 text-center text-sm">
        <Link className={textLink} href="/login">
          Go to sign in
        </Link>
      </p>
    </AuthShell>
  );
}
