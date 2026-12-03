"use client";

// One application: the job, where it stands, the notes, the draft and the history. Everything from
// the post is shown as plain text, and only safe links are clickable.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ApplicationDraft } from "@/components/application-draft";
import { ApplicationNotes } from "@/components/application-notes";
import {
  type ApplicationDetail,
  type ApplicationStatus,
  describeEvent,
  eventTime,
  postOf,
  STATUS_LABEL,
  STATUS_ORDER,
} from "@/lib/applications";
import { callOurApi } from "@/lib/browser-api";
import { REMOTE, salary, SENIORITY } from "@/lib/matches/format";
import { safeMailLink, safeWebLink } from "@/lib/matches/links";
import { messageFor } from "@/lib/messages";

type State = { detail: ApplicationDetail } | { problem: string } | { gone: true } | null;

function Job({ detail }: { detail: ApplicationDetail }) {
  const { job, score } = detail;
  const post = postOf(detail);
  const facts = [
    post.company,
    job?.remote_policy && REMOTE[job.remote_policy],
    job?.seniority && SENIORITY[job.seniority],
    job && salary(job),
    score !== null && `Match score ${score}`,
  ].filter(Boolean);
  const links = [safeWebLink(post.applyUrl), safeMailLink(post.applyEmail)].filter(
    (link) => link !== null,
  );
  return (
    <header>
      <h1 className="text-2xl font-semibold break-words">{post.title}</h1>
      <p className="mt-1 break-words text-slate-700">{facts.join(" · ")}</p>
      {post.deleted && (
        <p className="mt-2 rounded bg-slate-200 px-3 py-2 break-words">
          {post.deleted}. This is what your application kept: the title, company and apply contact.
        </p>
      )}
      {links.length > 0 && (
        <p className="mt-2 flex flex-wrap gap-4">
          {links.map((link) => (
            <a
              key={link.href}
              href={link.href}
              target="_blank"
              rel="noopener noreferrer"
              className="underline break-all"
            >
              {link.label}
            </a>
          ))}
        </p>
      )}
    </header>
  );
}

/** The status menu and "Stop tracking". */
function Standing({
  detail,
  onChange,
  onGone,
}: {
  detail: ApplicationDetail;
  onChange: (detail: ApplicationDetail) => void;
  onGone: () => void;
}) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [problem, setProblem] = useState("");

  async function move(status: ApplicationStatus) {
    setBusy(true);
    setProblem("");
    const result = await callOurApi<ApplicationDetail>(`/api/v1/applications/${detail.id}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
      contentType: "application/json",
    });
    setBusy(false);
    if (result.kind === "signed_out") router.replace(result.signIn);
    else if (result.kind === "ok") onChange(result.data);
    else if (result.code === "not_found") onGone();
    else setProblem(messageFor(result.code));
  }

  async function remove() {
    setBusy(true);
    setProblem("");
    const result = await callOurApi<void>(`/api/v1/applications/${detail.id}`, {
      method: "DELETE",
    });
    setBusy(false);
    if (result.kind === "signed_out") router.replace(result.signIn);
    // "not_found": already gone, for example removed in another tab.
    else if (result.kind === "ok" || result.code === "not_found") router.push("/applications");
    else setProblem(messageFor(result.code));
  }

  return (
    <div>
      <p className="flex flex-wrap items-center gap-4">
        <label className="flex items-center gap-2">
          Status
          <select
            className="rounded border border-slate-400 bg-white px-2 py-1 disabled:opacity-60"
            value={detail.status}
            disabled={busy}
            onChange={(event) => move(event.target.value as ApplicationStatus)}
          >
            {STATUS_ORDER.map((status) => (
              <option key={status} value={status}>
                {STATUS_LABEL[status]}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          className="text-red-700 underline"
          onClick={() => setConfirming(true)}
        >
          Stop tracking
        </button>
      </p>
      {confirming && (
        <div role="alert" className="mt-2 rounded bg-amber-100 px-3 py-2">
          <p>
            Stop tracking this job? Your notes, draft and history are deleted.
            {detail.job && " The job stays."}
          </p>
          <p className="mt-2 flex gap-4">
            <button type="button" className="underline" disabled={busy} onClick={remove}>
              Yes, delete them
            </button>
            <button type="button" className="underline" onClick={() => setConfirming(false)}>
              Keep it
            </button>
          </p>
        </div>
      )}
      {problem && (
        <p role="alert" className="mt-2 text-red-700">
          {problem}
        </p>
      )}
    </div>
  );
}

export function ApplicationView({ id }: { id: string }) {
  const router = useRouter();
  const [state, setState] = useState<State>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController(); // cancels the request if we leave the page
    callOurApi<ApplicationDetail>(`/api/v1/applications/${id}`, { signal: controller.signal })
      .then((result) => {
        if (controller.signal.aborted) return;
        if (result.kind === "signed_out") router.replace(result.signIn);
        else if (result.kind === "ok") setState({ detail: result.data });
        else if (result.code === "not_found") setState({ gone: true });
        else setState({ problem: messageFor(result.code) });
      })
      .catch(() => undefined); // only an abort throws
    return () => controller.abort();
  }, [id, router, attempt]);

  if (!state) return <p role="status">Loading the application…</p>;
  if ("gone" in state) {
    return (
      <p>
        This application is not there.{" "}
        <Link className="underline" href="/applications">
          See your applications
        </Link>
        .
      </p>
    );
  }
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

  const { detail } = state;
  // The editors keep their own unsaved text; a new `detail` only changes what counts as saved.
  const update = (next: ApplicationDetail) => setState({ detail: next });
  return (
    <div className="space-y-8">
      <div className="space-y-4">
        <Job detail={detail} />
        <Standing detail={detail} onChange={update} onGone={() => setState({ gone: true })} />
      </div>
      <ApplicationNotes id={id} saved={detail.notes} onSaved={update} />
      <ApplicationDraft
        id={id}
        saved={detail.email_draft}
        applyEmail={postOf(detail).applyEmail}
        onSaved={update}
      />
      <section aria-labelledby="history-heading">
        <h2 id="history-heading" className="text-lg font-semibold">
          History
        </h2>
        <ol className="mt-2 space-y-1 text-sm">
          {detail.events.map((event, index) => (
            <li key={`${index}-${event.created_at}`}>
              {describeEvent(event)} · {eventTime(event.created_at)}
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
