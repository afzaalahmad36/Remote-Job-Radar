"use client";

// One application: the job, where it stands, the notes, the draft and the history. Everything from
// the post is shown as plain text, and only safe links are clickable.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ApplicationDraft } from "@/components/application-draft";
import { ApplicationNotes } from "@/components/application-notes";
import { DidYouApply, mayNotHaveApplied } from "@/components/did-you-apply";
import { FollowUpDate } from "@/components/follow-up-date";
import { YourDetails } from "@/components/your-details";
import { ApplyLinks } from "@/components/ui/apply-links";
import { CompanyAvatar } from "@/components/ui/company-avatar";
import { Pill, STATUS_TONE } from "@/components/ui/pill";
import { LoadProblem } from "@/components/ui/states";
import { button, card, textLink } from "@/components/ui/styles";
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
import { messageFor } from "@/lib/messages";

type State = { detail: ApplicationDetail } | { problem: string } | { gone: true } | null;

interface JobProps {
  detail: ApplicationDetail;
  onChange: (detail: ApplicationDetail) => void;
}

function Job({ detail, onChange }: JobProps) {
  const [asking, setAsking] = useState(false);
  const { job, score } = detail;
  const post = postOf(detail);
  const facts = [
    post.company,
    job?.remote_policy && REMOTE[job.remote_policy],
    job?.seniority && SENIORITY[job.seniority],
    job && salary(job),
    score !== null && `Match score ${score}`,
  ].filter(Boolean);
  return (
    <header className="flex items-start gap-4">
      <CompanyAvatar name={post.company} size="lg" />
      <div className="min-w-0 flex-1">
        <h1 className="text-2xl font-bold tracking-tight break-words sm:text-3xl">{post.title}</h1>
        <p className="mt-1 break-words text-muted">{facts.join(" · ")}</p>
        {post.deleted && (
          <p className="mt-3 rounded-xl bg-sand px-4 py-3 text-sm break-words">
            {post.deleted}. This is what your application kept: the title, company, apply
            contact and link to the original post.
          </p>
        )}
        <p className="mt-4 flex flex-wrap items-center gap-2">
          <Pill tone={STATUS_TONE[detail.status]}>{STATUS_LABEL[detail.status]}</Pill>
          <ApplyLinks
            url={post.applyUrl}
            email={post.applyEmail}
            postUrl={post.postUrl}
            onApply={() => setAsking(true)}
          />
        </p>
        {asking && mayNotHaveApplied(detail.status) && (
          <div className="mt-4">
            <DidYouApply
              title={post.title}
              target={{ applicationId: detail.id, jobId: job?.id ?? null }}
              onApplied={(next) => {
                setAsking(false);
                onChange(next);
              }}
              onClose={() => setAsking(false)}
            />
          </div>
        )}
      </div>
    </header>
  );
}

/** The status menu, the reminder and "Stop tracking". */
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
    <div className="border-t border-line pt-4">
      <p className="flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-2 text-sm font-medium">
          Status
          <select
            className="min-h-9 rounded-full border border-line bg-white px-3 text-sm hover:border-orange-200 disabled:opacity-60"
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
          className={`${button.quiet} ml-auto text-rose-700 hover:bg-rose-50 hover:text-rose-800`}
          onClick={() => setConfirming(true)}
        >
          Stop tracking
        </button>
      </p>
      <FollowUpDate
        id={detail.id}
        saved={detail.follow_up_on}
        onSaved={onChange}
        onGone={onGone}
      />
      {confirming && (
        <div role="alert" className="mt-3 rounded-xl bg-amber-50 px-4 py-3 text-amber-950">
          <p>
            Stop tracking this job? Your notes, draft and history are deleted.
            {detail.job && " The job stays."}
          </p>
          <p className="mt-3 flex flex-wrap gap-2">
            <button
              type="button"
              className={`${button.primary} bg-rose-700 hover:bg-rose-800`}
              disabled={busy}
              onClick={remove}
            >
              Yes, delete them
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

  if (!state) return <p role="status" className="text-muted">Loading the application…</p>;
  if ("gone" in state) {
    return (
      <p className={`${card} p-6`}>
        This application is not there.{" "}
        <Link className={textLink} href="/applications">
          See your applications
        </Link>
        .
      </p>
    );
  }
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

  const { detail } = state;
  // The editors keep their own unsaved text; a new `detail` only changes what counts as saved.
  const update = (next: ApplicationDetail) => setState({ detail: next });
  return (
    <div className="space-y-6">
      <div className={`${card} space-y-5 p-6`}>
        <Job detail={detail} onChange={update} />
        <Standing detail={detail} onChange={update} onGone={() => setState({ gone: true })} />
      </div>
      {/* Notes and draft on the left, your details and the history beside them on a
          wide screen. */}
      <div className="grid items-start gap-6 lg:grid-cols-[1fr_20rem]">
        <div className="space-y-6">
          <ApplicationNotes id={id} saved={detail.notes} onSaved={update} />
          <ApplicationDraft
            id={id}
            jobId={detail.job?.id ?? null}
            title={postOf(detail).title}
            status={detail.status}
            saved={detail.email_draft}
            applyEmail={postOf(detail).applyEmail}
            onSaved={update}
          />
        </div>
        <div className="space-y-6">
          <YourDetails />
          <section aria-labelledby="history-heading" className={`${card} p-6`}>
            <h2 id="history-heading" className="text-lg font-semibold">
              History
            </h2>
            <ol className="mt-4 space-y-4 border-l-2 border-orange-100 pl-5 text-sm">
              {detail.events.map((event, index) => (
                <li key={`${index}-${event.created_at}`} className="relative">
                  <span
                    aria-hidden="true"
                    className="absolute top-1.5 -left-[1.6rem] size-2.5 rounded-full bg-orange-400 ring-4 ring-white"
                  />
                  {describeEvent(event)} · {eventTime(event.created_at)}
                </li>
              ))}
            </ol>
          </section>
        </div>
      </div>
    </div>
  );
}
