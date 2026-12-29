"use client";

// One collected job. The post comes from the internet: everything is shown as plain text, and
// only safe links are clickable.
import { useRouter } from "next/navigation";
import { useState } from "react";

import { TrackButton } from "@/components/track-button";
import { ApplyLinks } from "@/components/ui/apply-links";
import { CompanyAvatar } from "@/components/ui/company-avatar";
import { Chevron, Icon } from "@/components/ui/icon";
import { Pill, type Tone } from "@/components/ui/pill";
import { button, liftCard, toggle } from "@/components/ui/styles";
import { callOurApi } from "@/lib/browser-api";
import { EXTRACTION, type Job } from "@/lib/jobs";
import { postedDate, REMOTE, salary, SENIORITY } from "@/lib/matches/format";
import { messageFor } from "@/lib/messages";

const EXTRACTION_TONE: Record<Job["extraction_status"], Tone> = {
  pending: "amber",
  extracted: "green",
  extraction_failed: "rose",
  not_a_job: "stone",
};

/** Offered only for a job whose reading failed. */
function Retry({ jobId }: { jobId: string }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [queued, setQueued] = useState(false);

  async function retry() {
    setBusy(true);
    const result = await callOurApi(`/api/v1/jobs/${jobId}/extract`, { method: "POST" });
    setBusy(false);
    if (result.kind === "signed_out") router.replace(result.signIn);
    else if (result.kind === "ok") {
      setQueued(true);
      setMessage("Queued. Reload the page in a moment to see the result.");
    } else if (result.code === "conflict") setMessage("This job cannot be retried any more.");
    else setMessage(messageFor(result.code));
  }

  return (
    <p className="mt-3 flex flex-wrap items-center gap-3 text-sm">
      {!queued && (
        <button type="button" className={button.secondary} disabled={busy} onClick={retry}>
          <Icon name="refresh" />
          Try again
        </button>
      )}
      <span role="status">{message}</span>
    </p>
  );
}

export function JobCard({ job, sourceName }: { job: Job; sourceName?: string }) {
  const [reading, setReading] = useState(false);
  const title = job.title ?? "Untitled post";
  // The jobs endpoint types this as any text; an unknown word is shown as it is.
  const seniority =
    job.seniority && (SENIORITY[job.seniority as keyof typeof SENIORITY] ?? job.seniority);
  const pay = salary(job);
  const posted = postedDate(job.posted_at);

  return (
    <article className={liftCard}>
      <div className="flex items-start gap-4">
        <CompanyAvatar name={job.company} />
        <div className="min-w-0 flex-1">
          <h2 className="text-lg leading-snug font-semibold tracking-tight break-words">{title}</h2>
          {job.company && <p className="text-sm break-words text-muted">{job.company}</p>}
          {sourceName && (
            <p className="mt-0.5 text-xs break-words text-muted">From {sourceName}</p>
          )}
        </div>
      </div>
      <p className="mt-4 flex flex-wrap gap-1.5">
        <Pill tone={EXTRACTION_TONE[job.extraction_status]}>
          {EXTRACTION[job.extraction_status]}
        </Pill>
        {job.remote_policy && (
          <Pill
            tone={job.remote_policy === "remote" ? "green" : "blue"}
            icon={job.remote_policy === "remote" ? "globe" : "building"}
          >
            {REMOTE[job.remote_policy]}
          </Pill>
        )}
        {seniority && <Pill tone="violet">{seniority}</Pill>}
        {pay && <Pill tone="amber">{pay}</Pill>}
      </p>
      {job.stack.length > 0 && (
        <ul aria-label="Skills the job lists" className="mt-4 flex flex-wrap gap-1.5 text-sm">
          {job.stack.map((name, index) => (
            <li
              key={`${index}-${name}`}
              className="rounded-lg bg-sand px-2.5 py-0.5 break-all text-stone-700"
            >
              {name}
            </li>
          ))}
        </ul>
      )}
      <button
        type="button"
        aria-expanded={reading}
        className={`${toggle} mt-4`}
        onClick={() => setReading(!reading)}
      >
        {reading ? "Hide the post" : "Read the post"}
        <Chevron open={reading} />
      </button>
      {reading && (
        // It scrolls, so it takes keyboard focus.
        <pre
          role="region"
          aria-label="Post text"
          tabIndex={0}
          className="mt-2 max-h-96 overflow-auto rounded-xl bg-canvas p-4 font-sans text-sm break-words whitespace-pre-wrap text-stone-700"
        >
          {job.raw_text}
        </pre>
      )}
      {job.extraction_status === "extraction_failed" && <Retry jobId={job.id} />}
      {/* mt-auto keeps the actions at the bottom when cards in a row differ in height. */}
      <div className="mt-auto flex flex-wrap items-center gap-2 pt-5">
        {posted && <span className="text-xs text-muted">Posted {posted}</span>}
        <div className="ml-auto flex flex-wrap items-center justify-end gap-2">
          <TrackButton
            jobId={job.id}
            title={title}
            applicationId={job.application_id}
            status={job.application_status}
          />
          <ApplyLinks url={job.apply_url} email={job.apply_email} postUrl={job.post_url} />
        </div>
      </div>
    </article>
  );
}
