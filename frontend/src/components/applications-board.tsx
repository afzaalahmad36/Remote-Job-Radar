"use client";

// The board: one column per status. On a narrow screen the columns stack, in the same order.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { ApplicationCard } from "@/components/application-card";
import { FollowUps } from "@/components/follow-ups";
import {
  type Unanswered,
  UnansweredClicks,
  unansweredClicks,
} from "@/components/unanswered-clicks";
import { STATUS_TONE } from "@/components/ui/pill";
import { CardSkeletons, EmptyBox, LoadProblem } from "@/components/ui/states";
import { textLink } from "@/components/ui/styles";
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

type Loaded = { page: ApplicationPage; clicks: Unanswered[] };
type State = Loaded | { problem: string } | null; // null: still loading

// The dot before each column's name, in its status colour.
const DOT = {
  stone: "bg-stone-400",
  blue: "bg-sky-500",
  violet: "bg-violet-500",
  amber: "bg-amber-500",
  green: "bg-emerald-500",
  rose: "bg-rose-500",
} as const;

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
        else if (result.kind === "ok") {
          setState({ page: result.data, clicks: unansweredClicks(result.data.items) });
        } else setState({ problem: messageFor(result.code) });
      })
      .catch(() => undefined); // only an abort throws
    return () => controller.abort();
  }, [router, attempt]);

  if (!state) return <CardSkeletons label="Loading applications…" count={3} />;
  if ("problem" in state) {
    return (
      <LoadProblem
        problem={state.problem}
        onRetry={() => {
          setState(null);
          reload();
        }}
      />
    );
  }

  const { page, clicks } = state;
  const above = (
    <>
      {/* Said aloud by screen readers: a moved card leaves its column, a reminder its list. */}
      <p role="status" className="sr-only">
        {announcement}
      </p>
      <UnansweredClicks
        clicks={clicks}
        onApplied={(text) => {
          setAnnouncement(text);
          setState({ page, clicks: unansweredClicks(page.items) });
          reload();
        }}
        onNotYet={(text) => {
          setAnnouncement(text);
          setState({ page, clicks: unansweredClicks(page.items) });
        }}
      />
    </>
  );
  if (page.total === 0) {
    return (
      <>
        {above}
        <EmptyBox icon="columns">
          <p>
            You are not tracking any job yet. Start from{" "}
            <Link className={textLink} href="/">
              your matches
            </Link>
            .
          </p>
        </EmptyBox>
      </>
    );
  }

  const columns = groupByStatus(page.items);
  const note = truncationNote(page.items.length, page.total);
  return (
    <>
      {above}
      <FollowUps
        version={attempt}
        onChanged={(text) => {
          setAnnouncement(text);
          reload();
        }}
      />
      {note && <p className="mb-4 text-sm text-muted">{note}</p>}
      <div className="flex flex-col gap-5 md:flex-row md:gap-4 md:overflow-x-auto md:pb-3">
        {STATUS_ORDER.map((status) => (
          <section
            key={status}
            aria-labelledby={`column-${status}`}
            className="rounded-2xl border border-line bg-sand/60 p-3 md:w-64 md:shrink-0 xl:w-auto xl:min-w-0 xl:flex-1 xl:shrink"
          >
            <h2
              id={`column-${status}`}
              className="flex items-center gap-2 px-1 py-1 text-sm font-semibold"
            >
              <span
                aria-hidden="true"
                className={`size-2.5 rounded-full ${DOT[STATUS_TONE[status]]}`}
              />
              {STATUS_LABEL[status]} ({page.counts[status]})
            </h2>
            {columns[status].length === 0 ? (
              <p className="mt-2 rounded-xl border border-dashed border-line px-3 py-4 text-center text-sm">
                Nothing here.
              </p>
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
