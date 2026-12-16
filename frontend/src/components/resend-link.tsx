"use client";

import { useState } from "react";

import { errorCode, messageFor, UNAVAILABLE } from "@/lib/messages";

import { button } from "./ui/styles";

/** "Send it again" for a confirmation email, to the address the visitor typed. */
export function ResendLink({ email }: { email: string }) {
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState("");

  async function resend() {
    setBusy(true);
    setSent(false);
    setError("");
    try {
      const response = await fetch("/api/auth/resend-verification", {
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
    <div className="mt-4 space-y-3">
      <button type="button" onClick={resend} disabled={busy} className={button.secondary}>
        Send it again
      </button>
      {sent && (
        <p role="status" className="text-sm text-muted">
          If that address is waiting to be confirmed, we sent it a new link.
        </p>
      )}
      {error && (
        <p role="alert" className="rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {error}
        </p>
      )}
    </div>
  );
}
