"use client";

// One collected job. The post comes from the internet: everything is shown as plain text, and
// only safe links are clickable.
import { useRouter } from "next/navigation";
import { useState } from "react";

import { TrackButton } from "@/components/track-button";
import { callOurApi } from "@/lib/browser-api";
import { EXTRACTION, type Job } from "@/lib/jobs";
import { postedDate, REMOTE, salary, SENIORITY } from "@/lib/matches/format";
import { safeMailLink, safeWebLink } from "@/lib/matches/links";
import { messageFor } from "@/lib/messages";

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
    <p className="mt-2">
      {!queued && (
        <button type="button" className="underline" disabled={busy} onClick={retry}>
          Try again
        </button>
      )}{" "}
      <span role="status">{message}</span>
    </p>
  );
}

export function JobCard({ job, sourceName }: { job: Job; sourceName?: string }) {
  const [reading, setReading] = useState(false);
  const facts = [
    job.company,
    job.remote_policy && REMOTE[job.remote_policy],
    // The jobs endpoint types this as any text; an unknown word is shown as it is.
    job.seniority && (SENIORITY[job.seniority as keyof typeof SENIORITY] ?? job.seniority),
    salary(job),
    postedDate(job.posted_at) && `Posted ${postedDate(job.posted_at)}`,
    sourceName && `From ${sourceName}`,
  ].filter(Boolean);
  const links = [safeWebLink(job.apply_url), safeMailLink(job.apply_email)].filter(
    (link) => link !== null,
  );

  return (
    <article className="rounded border border-slate-300 p-4">
      <h2 className="text-lg font-semibold break-words">{job.title ?? "Untitled post"}</h2>
      <p className="mt-1 break-words text-slate-700">{facts.join(" · ")}</p>
      <p className="mt-1 text-sm">{EXTRACTION[job.extraction_status]}</p>
      {job.stack.length > 0 && (
        <ul aria-label="Skills the job lists" className="mt-2 flex flex-wrap gap-2 text-sm">
          {job.stack.map((name, index) => (
            <li key={`${index}-${name}`} className="rounded border px-2 py-0.5 break-all">
              {name}
            </li>
          ))}
        </ul>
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
      <button
        type="button"
        aria-expanded={reading}
        className="mt-2 underline"
        onClick={() => setReading(!reading)}
      >
        {reading ? "Hide the post" : "Read the post"}
      </button>
      {reading && (
        // It scrolls, so it takes keyboard focus.
        <pre
          role="region"
          aria-label="Post text"
          tabIndex={0}
          className="mt-2 max-h-96 overflow-auto rounded border border-slate-300 p-3 font-sans text-sm break-words whitespace-pre-wrap"
        >
          {job.raw_text}
        </pre>
      )}
      <TrackButton
        jobId={job.id}
        title={job.title ?? "Untitled post"}
        applicationId={job.application_id}
        status={job.application_status}
      />
      {job.extraction_status === "extraction_failed" && <Retry jobId={job.id} />}
    </article>
  );
}
