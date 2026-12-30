"use client";

// Change the password, or delete the account. Passwords live only in the form's own memory, are
// sent once to our server and are never stored or logged. Both calls end every session, so the
// page goes to the sign-in page when one works.
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useId, useState } from "react";

import { LoadProblem } from "@/components/ui/states";
import { button, card, field } from "@/components/ui/styles";
import {
  AFTER_DELETION,
  AFTER_PASSWORD_CHANGE,
  SESSION_OVER,
  sendAccountRequest,
} from "@/lib/account";
import type { components } from "@/lib/api/schema";
import { clearApplyClicks } from "@/lib/apply-clicks";
import { callOurApi } from "@/lib/browser-api";
import { messageFor, UNAVAILABLE } from "@/lib/messages";

type User = components["schemas"]["UserRead"];

const MIN_LENGTH = 8;
const MAX_LENGTH = 128;

function Problem({ id, children }: { id: string; children: string }) {
  return (
    <p id={id} role="alert" className="rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-800">
      {children}
    </p>
  );
}

function PasswordForm({ email }: { email: string }) {
  const router = useRouter();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const errorId = useId();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const current = String(form.get("current"));
    const next = String(form.get("new"));
    setError("");
    if (next !== String(form.get("confirm"))) {
      setError(messageFor("password_mismatch")); // nothing is sent
      return;
    }
    setBusy(true);
    const result = await sendAccountRequest("POST", "/api/account/password", {
      current_password: current,
      new_password: next,
    });
    if (result.kind === "done") {
      router.replace(AFTER_PASSWORD_CHANGE);
      return; // stay "busy" until the next page shows
    }
    if (result.kind === "signed_out") {
      router.replace(SESSION_OVER);
      return;
    }
    setError(result.code ? messageFor(result.code) : UNAVAILABLE);
    setBusy(false);
  }

  return (
    <section aria-labelledby="password-heading" className={`${card} p-6`}>
      <h2 id="password-heading" className="text-lg font-semibold">
        Change password
      </h2>
      <p className="mt-1 text-sm text-muted">
        You will be signed out everywhere, this device included, and sign in again with the new
        password.
      </p>
      <form method="post" onSubmit={submit} className="mt-4 space-y-4">
        {/* For a password manager: it files the new password under this account. Not for people. */}
        <input
          type="text"
          name="username"
          value={email}
          readOnly
          autoComplete="username"
          tabIndex={-1}
          aria-hidden="true"
          className="sr-only"
        />
        <label className="block text-sm font-medium">
          Current password
          <input
            className={field}
            type="password"
            name="current"
            autoComplete="current-password"
            maxLength={MAX_LENGTH}
            required
          />
        </label>
        <label className="block text-sm font-medium">
          New password
          <input
            className={field}
            type="password"
            name="new"
            autoComplete="new-password"
            minLength={MIN_LENGTH}
            maxLength={MAX_LENGTH}
            aria-describedby="new-password-hint"
            required
          />
        </label>
        <p id="new-password-hint" className="-mt-2 text-sm text-muted">
          {MIN_LENGTH} to {MAX_LENGTH} characters.
        </p>
        <label className="block text-sm font-medium">
          New password again
          <input
            className={field}
            type="password"
            name="confirm"
            autoComplete="new-password"
            minLength={MIN_LENGTH}
            maxLength={MAX_LENGTH}
            aria-describedby={error ? errorId : undefined}
            required
          />
        </label>
        {error && <Problem id={errorId}>{error}</Problem>}
        <button type="submit" disabled={busy} className={button.primary}>
          Change password
        </button>
      </form>
    </section>
  );
}

function DeleteAccount({ email }: { email: string }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const errorId = useId();
  // Compared the way the API stores an email: trimmed and in lower case.
  const confirmed = typed.trim().toLowerCase() === email.toLowerCase();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!confirmed) return;
    const password = String(new FormData(event.currentTarget).get("password"));
    setBusy(true);
    setError("");
    const result = await sendAccountRequest("DELETE", "/api/account", { password });
    if (result.kind === "done") {
      clearApplyClicks();
      router.replace(AFTER_DELETION);
      return;
    }
    if (result.kind === "signed_out") {
      router.replace(SESSION_OVER);
      return;
    }
    setError(result.code ? messageFor(result.code) : UNAVAILABLE);
    setBusy(false);
  }

  return (
    <section aria-labelledby="delete-heading" className={`${card} border-rose-200 p-6`}>
      <h2 id="delete-heading" className="text-lg font-semibold text-rose-900">
        Delete account
      </h2>
      <p className="mt-1 text-sm text-muted">
        This deletes your sources and the jobs collected from them, your CV, your preferences, your
        matches and your applications with their notes and drafts. It cannot be undone. Encrypted
        server backups made before today keep a copy until they expire (7 days unless the operator
        changed it).
      </p>
      {!open ? (
        <button type="button" className={`${button.secondary} mt-4`} onClick={() => setOpen(true)}>
          Delete my account…
        </button>
      ) : (
        <form method="post" onSubmit={submit} className="mt-4 space-y-4">
          <label className="block text-sm font-medium">
            Type your email address to confirm: <strong>{email}</strong>
            <input
              className={field}
              type="email"
              name="confirm-email"
              value={typed}
              onChange={(event) => setTyped(event.target.value)}
              autoComplete="off"
              spellCheck={false}
              // The user just asked for this form, so the field they must fill first is ready.
              autoFocus
              required
            />
          </label>
          <label className="block text-sm font-medium">
            Your password
            <input
              className={field}
              type="password"
              name="password"
              autoComplete="current-password"
              maxLength={MAX_LENGTH}
              aria-describedby={error ? errorId : undefined}
              required
            />
          </label>
          {error && <Problem id={errorId}>{error}</Problem>}
          <div className="flex flex-wrap gap-2">
            <button type="submit" disabled={busy || !confirmed} className={button.danger}>
              Delete my account for good
            </button>
            <button
              type="button"
              disabled={busy}
              className={button.secondary}
              onClick={() => {
                setOpen(false);
                setTyped("");
                setError("");
              }}
            >
              Cancel
            </button>
          </div>
        </form>
      )}
    </section>
  );
}

export function AccountPanel() {
  const router = useRouter();
  const [state, setState] = useState<{ user: User } | { problem: string } | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    callOurApi<User>("/api/v1/users/me", { signal: controller.signal })
      .then((result) => {
        if (controller.signal.aborted) return;
        if (result.kind === "signed_out") router.replace(result.signIn);
        else if (result.kind === "ok") setState({ user: result.data });
        else setState({ problem: messageFor(result.code) });
      })
      .catch(() => undefined); // only an abort throws
    return () => controller.abort();
  }, [router, attempt]);

  if (!state)
    return (
      <p role="status" className="text-muted">
        Loading…
      </p>
    );
  if ("problem" in state) {
    return (
      <LoadProblem
        problem={state.problem}
        onRetry={() => {
          setState(null);
          setAttempt((n) => n + 1);
        }}
      />
    );
  }
  return (
    <div className="space-y-6">
      <p className="text-muted">
        Signed in as <strong className="text-ink">{state.user.email}</strong>.
      </p>
      <PasswordForm email={state.user.email} />
      <DeleteAccount email={state.user.email} />
    </div>
  );
}
