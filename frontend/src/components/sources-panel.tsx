"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { CompanyForm } from "@/components/company-form";
import { SourceCard } from "@/components/source-card";
import { SourceForm } from "@/components/source-form";
import { EmptyBox, LoadProblem } from "@/components/ui/states";
import type { components } from "@/lib/api/schema";
import { callOurApi } from "@/lib/browser-api";
import { messageFor } from "@/lib/messages";
import type { Source } from "@/lib/sources";

type SourcePage = components["schemas"]["Page_SourceRead_"];
type State = { sources: Source[]; total: number } | { problem: string } | null;

// The API's largest page. Nobody is expected to follow more feeds than this.
const LIMIT = 100;

export function SourcesPanel() {
  const router = useRouter();
  const [state, setState] = useState<State>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    callOurApi<SourcePage>(`/api/v1/sources?limit=${LIMIT}`, { signal: controller.signal })
      .then((result) => {
        if (controller.signal.aborted) return;
        if (result.kind === "signed_out") router.replace(result.signIn);
        else if (result.kind === "error") setState({ problem: messageFor(result.code) });
        else setState({ sources: result.data.items, total: result.data.total });
      })
      .catch(() => undefined); // only an abort throws
    return () => controller.abort();
  }, [router, attempt]);

  /** Change the list, if there is one. */
  const update = useCallback((change: (sources: Source[]) => Source[]) => {
    setState((now) => {
      if (!now || !("sources" in now)) return now;
      const sources = change(now.sources);
      return { sources, total: now.total + sources.length - now.sources.length };
    });
  }, []);
  const replace = useCallback(
    (changed: Source) =>
      update((sources) => sources.map((s) => (s.id === changed.id ? changed : s))),
    [update],
  );

  const add = (added: Source) => update((sources) => [...sources, added]);

  if (!state) return <p role="status" className="text-muted">Loading…</p>;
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
    // A wide screen puts the forms beside the list; a phone stacks them.
    <div className="grid items-start gap-8 lg:grid-cols-[1fr_22rem]">
      <div className="space-y-4">
        {state.sources.length === 0 ? (
          <EmptyBox icon="feed">
            <p>No sources yet. Add a feed or a company.</p>
          </EmptyBox>
        ) : (
          <ul className="space-y-4">
            {state.sources.map((source) => (
              <li key={source.id}>
                <SourceCard
                  source={source}
                  onChange={replace}
                  onDeleted={(id) => update((sources) => sources.filter((s) => s.id !== id))}
                />
              </li>
            ))}
          </ul>
        )}
        {state.total > state.sources.length && (
          <p className="text-sm text-muted">
            Showing {state.sources.length} of {state.total} sources.
          </p>
        )}
      </div>
      <div className="space-y-6">
        <CompanyForm onAdded={add} />
        <SourceForm onAdded={add} />
      </div>
    </div>
  );
}
