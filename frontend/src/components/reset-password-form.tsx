"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { useLinkToken } from "@/lib/link-token";
import { errorCode, messageFor, UNAVAILABLE } from "@/lib/messages";

import { AuthShell } from "./ui/auth-shell";
import { button, field, textLink } from "./ui/styles";

export function ResetPasswordForm() {
  const token = useLinkToken();
  // Keyed by the token: a second link starts from a clean form.
  return <ResetForm key={token ?? ""} token={token} />;
}

function ResetForm({ token }: { token: string | null | undefined }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [code, setCode] = useState<string | null>("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const password = form.get("password");
    if (password !== form.get("again")) {
      setCode("password_mismatch");
      return;
    }
    setBusy(true);
    setCode("");
    try {
      const response = await fetch("/api/auth/reset-password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token, new_password: password }),
      });
      if (response.ok) {
        router.replace("/login?notice=password_reset");
        return; // stay "busy" until the next page shows
      }
      setCode(await errorCode(response));
    } catch {
      setCode(null);
    }
    setBusy(false);
  }

  const dead = token === null || code === "invalid_token";
  const message = code === "" ? "" : code === null ? UNAVAILABLE : messageFor(code);
  return (
    <AuthShell title="Choose a new password" intro="It signs you out everywhere else.">
      {dead && (
        <>
          <p role="alert" className="mt-4 rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-800">
            {messageFor("invalid_token")}
          </p>
          <p className="mt-6 text-center text-sm">
            <Link className={textLink} href="/forgot-password">
              Get a new link
            </Link>
          </p>
        </>
      )}
      {!dead && token && (
        <form method="post" onSubmit={submit} className="mt-6 space-y-4">
          <PasswordField label="New password" name="password" />
          <PasswordField label="New password again" name="again" />
          {message && (
            <p role="alert" className="rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-800">
              {message}
            </p>
          )}
          <button type="submit" disabled={busy} className={`${button.primary} w-full`}>
            Change password
          </button>
        </form>
      )}
    </AuthShell>
  );
}

function PasswordField({ label, name }: { label: string; name: string }) {
  return (
    <label className="block text-sm font-medium">
      {label}
      <input
        className={field}
        type="password"
        name={name}
        autoComplete="new-password"
        minLength={8}
        maxLength={128}
        required
      />
    </label>
  );
}
