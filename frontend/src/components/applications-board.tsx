"use client";

// The board: one column per status. On a narrow screen the columns stack, in the same order.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { ApplicationCard } from "@/components/application-card";
import {
  type ApplicationPage,
  BOARD_LIMIT,
  groupByStatus,
  STATUS_LABEL,
  STATUS_ORDER,
  truncationNote,
} from "@/lib/applications";
import { callOurApi } from "@/lib/browser-api";
import { messageFor } from "@/lib/messages";

type State = { page: ApplicationPage } | { problem: string } | null; // null: still loading

export function ApplicationsBoard() {
  const router = useRouter();
  const [state, setState] = useState<State>(null);
  const [attempt, setAttempt] = useState(0);
  const [announcement, setAnnouncement] = useState("");
  // Reads the board again; what is on screen stays until the new answer arrives.
  const reload = useCallback(() => setAttempt((n) => n + 1), []);

  useEffect(() => {
    const controller = new AbortController(); // cancels the request if we leave the page
    callOurApi<ApplicationPage>(`/api/v1/applications?limit=${BOARD_LIMIT}`, {
      signal: controller.signal,
    })
      .then((result) => {
        if (controller.signal.aborted) return;
        if (result.kind === "signed_out") router.replace(result.signIn);
        else if (result.kind === "ok") setState({ page: result.data });
        else setState({ problem: messageFor(result.code) });
      })
      .catch(() => undefined); // only an abort throws
    return () => controller.abort();
  }, [router, attempt]);

  if (!state) return <p role="status">Loading applications…</p>;
  if ("problem" in state) {
    return (
      <>
        <p role="alert">{state.problem}</p>
        <button
          type="button"
          className="mt-3 underline"
          onClick={() => {
            setState(null);
            reload();
          }}
        >
          Try again
        </button>
      </>
    );
  }

  const { page } = state;
  if (page.total === 0) {
    return (
      <p>
        You are not tracking any job yet. Start from{" "}
        <Link className="underline" href="/">
          your matches
        </Link>
        .
      </p>
    );
  }

  const columns = groupByStatus(page.items);
  const note = truncationNote(page.items.length, page.total);
  return (
    <>
      {/* Said aloud by screen readers: a moved card leaves its column. */}
      <p role="status" className="sr-only">
        {announcement}
      </p>
      {note && <p className="mb-3 text-sm">{note}</p>}
      <div className="flex flex-col gap-6 md:flex-row md:gap-4 md:overflow-x-auto md:pb-3">
        {STATUS_ORDER.map((status) => (
          <section
            key={status}
            aria-labelledby={`column-${status}`}
            className="rounded bg-slate-100 p-3 md:w-72 md:shrink-0"
          >
            <h2 id={`column-${status}`} className="font-semibold">
              {STATUS_LABEL[status]} ({page.counts[status]})
            </h2>
            {columns[status].length === 0 ? (
              <p className="mt-2 text-sm text-slate-600">Nothing here.</p>
            ) : (
              <ul className="mt-2 space-y-3">
                {columns[status].map((application) => (
                  <li key={application.id}>
                    <ApplicationCard
                      application={application}
                      onMoved={(title, to) => {
                        setAnnouncement(`Moved ${title} to ${STATUS_LABEL[to]}.`);
                        reload();
                      }}
                      onGone={reload}
                    />
                  </li>
                ))}
              </ul>
            )}
          </section>
        ))}
      </div>
    </>
  );
}
