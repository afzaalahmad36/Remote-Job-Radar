"use client";

// Everything signed-in sits inside this. It is not what protects the data (the `/api` routes do):
// it only sends a visitor without a session to the sign-in page.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";

import type { components } from "@/lib/api/schema";
import { callOurApi } from "@/lib/browser-api";
import { errorCode, messageFor } from "@/lib/messages";
import { confirmLeave } from "@/lib/unsaved";

type User = components["schemas"]["UserRead"];
type State = { user: User } | { problem: string } | null; // null: still loading

const SIGN_OUT_FAILED = "Signing out did not work. Try again.";

/** Where to go after signing out, or null if it did not happen. */
async function requestSignOut(): Promise<string | null> {
  try {
    const response = await fetch("/api/auth/logout", { method: "POST" });
    if (response.ok) return "/login";
    // "not_revoked": the cookies are gone, only the server-side session could not be ended.
    return (await errorCode(response)) === "not_revoked" ? "/login?notice=not_revoked" : null;
  } catch {
    return null;
  }
}

function Waiting({ problem, onRetry }: { problem?: string; onRetry: () => void }) {
  return (
    <main className="mx-auto max-w-2xl px-4 py-12">
      <h1 className="text-2xl font-semibold">Remote Job Radar</h1>
      {!problem ? (
        <p role="status" className="mt-3">
          Loading…
        </p>
      ) : (
        <>
          <p role="alert" className="mt-3">
            {problem}
          </p>
          <button type="button" onClick={onRetry} className="mt-3 underline">
            Try again
          </button>
        </>
      )}
    </main>
  );
}

export function SessionGate({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [state, setState] = useState<State>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let stale = false; // the component went away, or a newer attempt started
    void callOurApi<User>("/api/v1/users/me").then((result) => {
      if (stale) return;
      if (result.kind === "signed_out") router.replace(result.signIn);
      else if (result.kind === "ok") setState({ user: result.data });
      else setState({ problem: messageFor(result.code) });
    });
    return () => {
      stale = true;
    };
  }, [router, attempt]);

  if (!state || "problem" in state) {
    const retry = () => {
      setState(null);
      setAttempt((n) => n + 1);
    };
    return <Waiting problem={state?.problem} onRetry={retry} />;
  }

  async function signOut() {
    if (!confirmLeave()) return; // a button, so no link click to catch
    const next = await requestSignOut();
    if (next) router.replace(next);
    else setState({ problem: SIGN_OUT_FAILED });
  }

  return (
    <>
      <header className="flex flex-wrap items-center justify-between gap-2 border-b px-4 py-3">
        <span className="font-semibold">Remote Job Radar</span>
        {/* Each link at least 24px wide, so a short one such as "CV" can be tapped. */}
        <nav aria-label="Main" className="flex flex-wrap gap-4 [&>a]:min-w-6 [&>a]:text-center">
          <Link className="underline" href="/">
            Matches
          </Link>
          <Link className="underline" href="/jobs">
            Jobs
          </Link>
          <Link className="underline" href="/applications">
            Applications
          </Link>
          <Link className="underline" href="/sources">
            Sources
          </Link>
          <Link className="underline" href="/cv">
            CV
          </Link>
          <Link className="underline" href="/preferences">
            Preferences
          </Link>
        </nav>
        <span className="flex items-center gap-3">
          <span className="break-all">{state.user.email}</span>
          <button type="button" onClick={signOut} className="underline">
            Sign out
          </button>
        </span>
      </header>
      {children}
    </>
  );
}
