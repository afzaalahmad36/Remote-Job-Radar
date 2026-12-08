"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type ReactNode, useCallback, useEffect, useState } from "react";

import { MatchCard } from "@/components/match-card";
import { Pager } from "@/components/pager";
import { ScoringStatus } from "@/components/scoring-status";
import { Icon, type IconName } from "@/components/ui/icon";
import { button, card, textLink } from "@/components/ui/styles";
import { callOurApi } from "@/lib/browser-api";
import { type Filters, filtersAddress, matchesPath, PAGE_SIZE } from "@/lib/matches/filters";
import { embeddingsNotice, type MatchPage } from "@/lib/matches/format";
import { messageFor } from "@/lib/messages";

type State = { page: MatchPage } | { problem: string } | null; // null: still loading

/** A friendly box for an empty list: an icon, then what to do. */
function EmptyBox({ icon, children }: { icon: IconName; children: ReactNode }) {
  return (
    <div className={`${card} flex flex-col items-center px-6 py-12 text-center`}>
      <span className="grid size-12 place-items-center rounded-2xl bg-orange-50 text-orange-700">
        <Icon name={icon} className="size-6" />
      </span>
      <div className="mt-4 max-w-md text-muted">{children}</div>
    </div>
  );
}

/** Why the list is empty, and what to do about it. */
function Empty({ page, filters }: { page: MatchPage; filters: Filters }) {
  if (page.scoring.state === "no_cv") {
    return (
      <EmptyBox icon="file">
        <p>
          <Link className={textLink} href="/cv">
            Upload a CV
          </Link>{" "}
          to see matches.
        </p>
      </EmptyBox>
    );
  }
  if (page.scoring.state === "pending" || page.scoring.state === "running") {
    return (
      <EmptyBox icon="sparkle">
        <p>No scores to show yet.</p>
      </EmptyBox>
    );
  }
  const narrowed = filters.min !== null || Boolean(filters.source) || filters.page > 1;
  return (
    <EmptyBox icon="search">
      <p>
        No matches to show. {!filters.all && "Jobs that fail your preferences are hidden. "}
        {narrowed && (
          <Link className={textLink} href="/">
            Clear the filters
          </Link>
        )}
      </p>
    </EmptyBox>
  );
}

/** Three facts from the answer itself, so they cost no extra request. */
function Stats({ page }: { page: MatchPage }) {
  const best = page.items[0]?.score; // the list is ranked by score
  const tiles = [
    { value: String(page.total), label: page.total === 1 ? "match" : "matches", status: true },
    { value: best === undefined ? "–" : String(best), label: "best score", status: false },
    {
      value: page.scoring.embeddings_enabled ? "Skills + text" : "Skills only",
      label: "what scores use",
      status: false,
    },
  ];
  return (
    <div className="mb-6 grid grid-cols-3 gap-3">
      {tiles.map(({ value, label, status }) => (
        <p
          key={label}
          role={status ? "status" : undefined}
          className={`${card} px-4 py-3`}
        >
          <b className="block text-lg leading-tight font-bold tracking-tight sm:text-2xl">{value}</b>
          <span className="text-xs text-muted sm:text-sm">{label}</span>
        </p>
      ))}
    </div>
  );
}

/** Grey placeholder cards while the first answer is on its way. */
function Loading() {
  return (
    <div>
      <p role="status" className="sr-only">
        Loading matches…
      </p>
      <div aria-hidden="true" className="grid animate-pulse gap-5 md:grid-cols-2">
        {[0, 1, 2, 3].map((n) => (
          <div key={n} className={`${card} h-48 p-5`}>
            <div className="flex gap-4">
              <div className="size-12 rounded-xl bg-sand" />
              <div className="flex-1 space-y-2">
                <div className="h-4 w-2/3 rounded bg-sand" />
                <div className="h-3 w-1/3 rounded bg-sand" />
              </div>
            </div>
            <div className="mt-6 h-3 w-1/2 rounded bg-sand" />
            <div className="mt-3 h-3 w-3/4 rounded bg-sand" />
          </div>
        ))}
      </div>
    </div>
  );
}

/** Give it a `key` that changes with the filters: it then starts again from "loading". */
export function MatchList({ filters }: { filters: Filters }) {
  const router = useRouter();
  const [state, setState] = useState<State>(null);
  const [attempt, setAttempt] = useState(0);
  const path = matchesPath(filters);
  // Reads the list again; what is on screen stays until the new answer arrives.
  const reload = useCallback(() => setAttempt((n) => n + 1), []);

  useEffect(() => {
    const controller = new AbortController(); // cancels the request if we leave the page
    callOurApi<MatchPage>(path, { signal: controller.signal })
      .then((result) => {
        if (controller.signal.aborted) return;
        if (result.kind === "signed_out") router.replace(result.signIn);
        else if (result.kind === "ok") setState({ page: result.data });
        else setState({ problem: messageFor(result.code) });
      })
      .catch(() => undefined); // only an abort throws
    return () => controller.abort();
  }, [path, router, attempt]);

  if (!state) return <Loading />;
  if ("problem" in state) {
    return (
      <>
        <p role="alert" className="rounded-2xl bg-rose-50 px-4 py-3 text-rose-800">
          {state.problem}
        </p>
        <button
          type="button"
          className={`${button.secondary} mt-3`}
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
  const notice = embeddingsNotice(page);
  return (
    <>
      <ScoringStatus scoring={page.scoring} onChange={reload} />
      {page.items.length === 0 ? (
        <Empty page={page} filters={filters} />
      ) : (
        <>
          <Stats page={page} />
          {notice && (
            <p className="mb-5 flex items-center gap-2 rounded-2xl bg-sand px-4 py-3 text-sm text-stone-700">
              <Icon name="alert" />
              {notice}
            </p>
          )}
          <ul className="grid gap-5 md:grid-cols-2">
            {page.items.map((match, index) => {
              const featured = index === 0 && filters.page === 1;
              return (
                <li key={match.job.id} className={featured ? "md:col-span-2" : undefined}>
                  <MatchCard
                    match={match}
                    embeddingsEnabled={page.scoring.embeddings_enabled}
                    featured={featured}
                  />
                </li>
              );
            })}
          </ul>
        </>
      )}
      <Pager
        page={filters.page}
        total={page.total}
        size={PAGE_SIZE}
        address={(number) => filtersAddress({ ...filters, page: number })}
      />
    </>
  );
}
