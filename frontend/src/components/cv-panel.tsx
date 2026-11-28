"use client";

// The CV page's content. The CV text lives only in this component's memory: never in browser
// storage, the address or a log.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { type Cv, CvUpload } from "@/components/cv-upload";
import { SkillsEditor } from "@/components/skills-editor";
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
    <section aria-labelledby="stored">
      <h2 id="stored" className="text-lg font-semibold">
        Stored CV
      </h2>
      <p>{facts.join(" · ")}</p>
      <details className="mt-2">
        <summary className="cursor-pointer underline">What we stored</summary>
        <p className="mt-2 text-sm text-slate-700">
          Only the text is kept, not your file. Email addresses, phone numbers and links were hidden
          before saving. Names stay.
        </p>
        {/* It scrolls, so it must take keyboard focus, or arrow keys cannot reach the rest. */}
        <pre
          role="region"
          aria-label="Stored CV text"
          tabIndex={0}
          className="mt-2 max-h-96 overflow-auto rounded border border-slate-300 p-3 font-sans text-sm break-words whitespace-pre-wrap"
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
        <button type="button" className="text-red-700 underline" onClick={() => setConfirming(true)}>
          Delete CV
        </button>
      ) : (
        <div role="alert" className="rounded bg-amber-100 px-3 py-2">
          <p>Delete your CV and the scores made from it? This cannot be undone.</p>
          <p className="mt-2 flex gap-4">
            <button type="button" className="underline" disabled={busy} onClick={remove}>
              Yes, delete it
            </button>
            <button type="button" className="underline" onClick={() => setConfirming(false)}>
              Keep it
            </button>
          </p>
        </div>
      )}
      {problem && <p role="alert">{problem}</p>}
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

  if (!state) return <p role="status">Loading…</p>;
  if ("problem" in state) {
    return (
      <>
        <p role="alert">{state.problem}</p>
        <button
          type="button"
          className="mt-3 underline"
          onClick={() => {
            setState(null);
            setAttempt((n) => n + 1);
          }}
        >
          Try again
        </button>
      </>
    );
  }

  const { cv } = state;
  return (
    <div className="space-y-6">
      {notice === "saved" && (
        <p role="status" className="rounded bg-green-100 px-3 py-2">
          CV saved. Your jobs are being scored.{" "}
          <Link className="underline" href="/">
            See your matches
          </Link>
        </p>
      )}
      {notice === "deleted" && (
        <p role="status" className="rounded bg-green-100 px-3 py-2">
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
