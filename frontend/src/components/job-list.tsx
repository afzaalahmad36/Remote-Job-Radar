"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";

import { JobCard } from "@/components/job-card";
import { Pager } from "@/components/pager";
import { SourceSelect } from "@/components/source-select";
import { CardSkeletons, EmptyBox, LoadProblem } from "@/components/ui/states";
import { button, card, textLink } from "@/components/ui/styles";
import type { components } from "@/lib/api/schema";
import { callOurApi } from "@/lib/browser-api";
import {
  type JobFilters,
  type JobPage,
  jobsAddress,
  jobsPath,
  JOBS_PER_PAGE,
  parseJobFilters,
} from "@/lib/jobs";
import { messageFor } from "@/lib/messages";

type SourcePage = components["schemas"]["Page_SourceRead_"];
type State = { page: JobPage; names: Map<string, string> } | { problem: string } | null;

export function JobFilterForm({ filters }: { filters: JobFilters }) {
  const router = useRouter();

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const chosen = new FormData(event.currentTarget).get("source");
    router.push(jobsAddress(parseJobFilters({ source: String(chosen ?? "") })));
  }

  return (
    <form onSubmit={apply} className={`${card} flex flex-wrap items-end gap-4 p-4`}>
      <SourceSelect defaultValue={filters.source} />
      <button type="submit" className={`${button.primary} min-h-10`}>
        Apply
      </button>
    </form>
  );
}

/** Give it a `key` that changes with the filters: it then starts again from "loading". */
export function JobList({ filters }: { filters: JobFilters }) {
  const router = useRouter();
  const [state, setState] = useState<State>(null);
  const [attempt, setAttempt] = useState(0);
  const path = jobsPath(filters);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    Promise.all([
      callOurApi<JobPage>(path, { signal }),
      // Only for the feed names; the jobs are shown even if this fails.
      callOurApi<SourcePage>("/api/v1/sources?limit=100", { signal }),
    ])
      .then(([jobs, sources]) => {
        if (signal.aborted) return;
        if (jobs.kind === "signed_out") router.replace(jobs.signIn);
        else if (jobs.kind === "error") setState({ problem: messageFor(jobs.code) });
        else {
          const known = sources.kind === "ok" ? sources.data.items : [];
          const names = new Map(known.map((source) => [source.id, source.name]));
          setState({ page: jobs.data, names });
        }
      })
      .catch(() => undefined); // only an abort throws
    return () => controller.abort();
  }, [path, router, attempt]);

  if (!state) return <CardSkeletons label="Loading jobs…" />;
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

  const { page, names } = state;
  return (
    <>
      {page.items.length === 0 ? (
        <EmptyBox icon="briefcase">
          <p>
            No jobs to show.{" "}
            <Link className={textLink} href="/sources">
              Add or sync a source
            </Link>
            .
          </p>
        </EmptyBox>
      ) : (
        <>
          <p role="status" className="mb-4 text-sm font-medium text-muted">
            {page.total} {page.total === 1 ? "job" : "jobs"}
          </p>
          <ul className="grid gap-5 md:grid-cols-2">
            {page.items.map((job) => (
              <li key={job.id}>
                <JobCard job={job} sourceName={names.get(job.source_id)} />
              </li>
            ))}
          </ul>
        </>
      )}
      <Pager
        page={filters.page}
        total={page.total}
        size={JOBS_PER_PAGE}
        address={(number) => jobsAddress({ ...filters, page: number })}
      />
    </>
  );
}
