"use client";

// The CV page's content. The CV text lives only in this component's memory: never in browser
// storage, the address or a log.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { type Cv, CvUpload } from "@/components/cv-upload";
import { SkillsEditor } from "@/components/skills-editor";
import { Chevron, Icon } from "@/components/ui/icon";
import { LoadProblem } from "@/components/ui/states";
import { button, card, textLink } from "@/components/ui/styles";
import { callOurApi } from "@/lib/browser-api";
import { postedDate } from "@/lib/matches/format";
import { messageFor } from "@/lib/messages";

// cv null: the user has none. problem: we could not find out.
type State = { cv: Cv | null } | { problem: string } | null; // null: still loading

function StoredCv({ cv }: { cv: Cv }) {
  const facts = [
    cv.source_format === "pdf" ? "PDF" : "Text",
    cv.page_count !== null && `${cv.page_count} ${cv.page_count === 1 ? "page" : "pages"}`,
    `${cv.char_count.toLocaleString("en-US")} characters`,
    `saved ${postedDate(cv.updated_at)}`,
  ].filter(Boolean);
  return (
    <section aria-labelledby="stored" className={`${card} p-6`}>
      <div className="flex items-center gap-4">
        <span
          aria-hidden="true"
          className="grid size-12 shrink-0 place-items-center rounded-2xl bg-orange-50 text-orange-700"
        >
          <Icon name="file" className="size-6" />
        </span>
        <div>
          <h2 id="stored" className="text-lg font-semibold">
            Stored CV
          </h2>
          <p className="text-sm text-muted">{facts.join(" · ")}</p>
        </div>
      </div>
      <details className="group mt-4">
        <summary className="inline-flex min-h-8 cursor-pointer list-none items-center [&::-webkit-details-marker]:hidden gap-1 text-sm font-semibold text-orange-800 hover:text-orange-950">
          What we stored
          <span className="transition-transform group-open:rotate-180">
            <Chevron open={false} />
          </span>
        </summary>
        <p className="mt-2 text-sm text-muted">
          Only the text is kept, not your file. Email addresses, phone numbers and links were hidden
          before saving. Names stay.
        </p>
        {/* It scrolls, so it must take keyboard focus, or arrow keys cannot reach the rest. */}
        <pre
          role="region"
          aria-label="Stored CV text"
          tabIndex={0}
          className="mt-3 max-h-96 overflow-auto rounded-xl bg-canvas p-4 font-sans text-sm break-words whitespace-pre-wrap text-stone-700"
        >
          {cv.text}
        </pre>
      </details>
    </section>
  );
}

function DeleteCv({ onDeleted }: { onDeleted: () => void }) {
  const router = useRouter();
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  async function remove() {
    setBusy(true);
    setProblem("");
    const result = await callOurApi<void>("/api/v1/cv", { method: "DELETE" });
    setBusy(false);
    if (result.kind === "signed_out") router.replace(result.signIn);
    // "not_found": already gone, for example deleted in another tab.
    else if (result.kind === "ok" || result.code === "not_found") onDeleted();
    else setProblem(messageFor(result.code));
  }

  return (
    <div>
      {!confirming ? (
        <button
          type="button"
          className={`${button.quiet} text-rose-700 hover:bg-rose-50 hover:text-rose-800`}
          onClick={() => setConfirming(true)}
        >
          Delete CV
        </button>
      ) : (
        <div role="alert" className="rounded-xl bg-amber-50 px-4 py-3 text-amber-950">
          <p>Delete your CV and the scores made from it? This cannot be undone.</p>
          <p className="mt-3 flex flex-wrap gap-2">
            <button
              type="button"
              className={`${button.primary} bg-rose-700 hover:bg-rose-800`}
              disabled={busy}
              onClick={remove}
            >
              Yes, delete it
            </button>
            <button type="button" className={button.secondary} onClick={() => setConfirming(false)}>
              Keep it
            </button>
          </p>
        </div>
      )}
      {problem && (
        <p role="alert" className="mt-2 text-sm text-rose-800">
          {problem}
        </p>
      )}
    </div>
  );
}

export function CvPanel() {
  const router = useRouter();
  const [state, setState] = useState<State>(null);
  const [attempt, setAttempt] = useState(0);
  const [notice, setNotice] = useState<"saved" | "deleted" | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    callOurApi<Cv>("/api/v1/cv", { signal: controller.signal })
      .then((result) => {
        if (controller.signal.aborted) return;
        if (result.kind === "signed_out") router.replace(result.signIn);
        else if (result.kind === "ok") setState({ cv: result.data });
        else if (result.code === "not_found") setState({ cv: null });
        else setState({ problem: messageFor(result.code) });
      })
      .catch(() => undefined); // only an abort throws
    return () => controller.abort();
  }, [router, attempt]);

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

  const { cv } = state;
  return (
    <div className="space-y-6">
      {notice === "saved" && (
        <p role="status" className="rounded-2xl bg-emerald-50 px-4 py-3 text-emerald-900">
          CV saved. Your jobs are being scored.{" "}
          <Link className={textLink} href="/">
            See your matches
          </Link>
        </p>
      )}
      {notice === "deleted" && (
        <p role="status" className="rounded-2xl bg-emerald-50 px-4 py-3 text-emerald-900">
          Your CV and its scores were deleted.
        </p>
      )}
      {cv && <StoredCv key={`cv ${cv.updated_at}`} cv={cv} />}
      {/* A new CV means new skills: the key makes the editor read them again. */}
      {cv && <SkillsEditor key={`skills ${cv.updated_at}`} />}
      <CvUpload
        replacing={cv !== null}
        onSaved={(saved) => {
          setState({ cv: saved });
          setNotice("saved");
        }}
      />
      {cv && (
        <DeleteCv
          onDeleted={() => {
            setState({ cv: null });
            setNotice("deleted");
          }}
        />
      )}
    </div>
  );
}
