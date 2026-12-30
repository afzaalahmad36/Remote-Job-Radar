"use client";

// Everything signed-in sits inside this. It is not what protects the data (the `/api` routes do):
// it only sends a visitor without a session to the sign-in page.
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";

import type { components } from "@/lib/api/schema";
import { claimApplyClicks, clearApplyClicks } from "@/lib/apply-clicks";
import { callOurApi } from "@/lib/browser-api";
import { errorCode, messageFor } from "@/lib/messages";
import { confirmLeave } from "@/lib/unsaved";

import { Brand } from "./ui/brand";
import { Icon, type IconName } from "./ui/icon";
import { button } from "./ui/styles";

type User = components["schemas"]["UserRead"];
type State = { user: User } | { problem: string } | null; // null: still loading

const SIGN_OUT_FAILED = "Signing out did not work. Try again.";

const PAGES: { href: string; label: string; icon: IconName }[] = [
  { href: "/", label: "Matches", icon: "sparkle" },
  { href: "/jobs", label: "Jobs", icon: "briefcase" },
  { href: "/applications", label: "Applications", icon: "columns" },
  { href: "/sources", label: "Sources", icon: "feed" },
  { href: "/cv", label: "CV", icon: "file" },
  { href: "/details", label: "My details", icon: "user" },
  { href: "/preferences", label: "Preferences", icon: "sliders" },
];

/** True when `path` is that page or one below it ("/applications/<id>" is Applications). */
function isCurrent(href: string, path: string): boolean {
  return href === "/" ? path === "/" : path === href || path.startsWith(`${href}/`);
}

function MainNav() {
  const path = usePathname();
  return (
    // Below 1280px the tabs get their own row and scroll sideways inside it, not the page.
    <nav
      aria-label="Main"
      className="order-last -mx-1 flex w-[calc(100%+0.5rem)] gap-1 overflow-x-auto pb-1 xl:order-none xl:mx-0 xl:w-auto xl:pb-0"
    >
      {PAGES.map(({ href, label, icon }) => {
        const current = isCurrent(href, path);
        return (
          <Link
            key={href}
            href={href}
            aria-current={current ? "page" : undefined}
            className={`flex min-h-9 shrink-0 items-center gap-2 rounded-full px-2.5 text-sm font-medium transition-colors ${
              current ? "bg-orange-100 text-orange-900" : "text-muted hover:bg-sand hover:text-ink"
            }`}
          >
            <Icon name={icon} />
            {label}
          </Link>
        );
      })}
    </nav>
  );
}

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
    <main className="mx-auto max-w-md px-4 py-16">
      <h1>
        <Brand />
      </h1>
      {!problem ? (
        <p role="status" className="mt-6 text-muted">
          Loading…
        </p>
      ) : (
        <>
          <p role="alert" className="mt-6 rounded-xl bg-rose-50 px-4 py-3 text-rose-800">
            {problem}
          </p>
          <button type="button" onClick={onRetry} className={`${button.secondary} mt-4`}>
            <Icon name="refresh" />
            Try again
          </button>
        </>
      )}
    </main>
  );
}

export function SessionGate({ children }: { children: ReactNode }) {
  const router = useRouter();
  const path = usePathname();
  const [state, setState] = useState<State>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let stale = false; // the component went away, or a newer attempt started
    void callOurApi<User>("/api/v1/users/me").then((result) => {
      if (stale) return;
      if (result.kind === "signed_out") router.replace(result.signIn);
      else if (result.kind === "ok") {
        claimApplyClicks(result.data.id); // before any page inside can read the list
        setState({ user: result.data });
      } else setState({ problem: messageFor(result.code) });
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
    if (next) {
      clearApplyClicks();
      router.replace(next);
    } else setState({ problem: SIGN_OUT_FAILED });
  }

  return (
    <>
      <header className="sticky top-0 z-20 border-b border-line bg-canvas/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
          <Brand />
          <MainNav />
          <div className="ml-auto flex min-w-0 items-center gap-2">
            <Link
              href="/account"
              aria-current={path === "/account" ? "page" : undefined}
              className="flex min-w-0 items-center gap-2 rounded-full pr-2 hover:bg-sand"
            >
              <span
                aria-hidden="true"
                className="grid size-8 shrink-0 place-items-center rounded-full bg-linear-to-br from-amber-200 to-orange-300 text-sm font-bold text-orange-950"
              >
                {state.user.email.charAt(0).toUpperCase()}
              </span>
              {/* Said first, and only to screen readers: the link's name must contain what is shown. */}
              <span className="sr-only">Account: </span>
              <span className="min-w-0 max-w-36 truncate text-sm text-muted" title={state.user.email}>
                {state.user.email}
              </span>
            </Link>
            <button type="button" onClick={signOut} className={button.quiet}>
              <Icon name="signOut" />
              Sign out
            </button>
          </div>
        </div>
      </header>
      {children}
    </>
  );
}
