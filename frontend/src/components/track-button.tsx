"use client";

// On a match or job card: start tracking the job, or show where its application stands.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { applicationAddress, type ApplicationStatus, STATUS_LABEL } from "@/lib/applications";
import { callOurApi } from "@/lib/browser-api";
import { messageFor } from "@/lib/messages";

interface Props {
  jobId: string;
  title: string; // names the button for a screen reader: a list has one per card
  applicationId?: string | null; // set when the job is tracked already
  status?: ApplicationStatus | null;
}

export function TrackButton({ jobId, title, applicationId, status }: Props) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [created, setCreated] = useState<{ id: string; status: ApplicationStatus } | null>(null);
  const [elsewhere, setElsewhere] = useState(false); // tracked, but we were not told its id
  const [problem, setProblem] = useState("");
  const known = applicationId && status ? { id: applicationId, status } : null;
  const tracked = created ?? known;

  async function track() {
    setBusy(true);
    setProblem("");
    const result = await callOurApi<{ id: string; status: ApplicationStatus }>(
      "/api/v1/applications",
      { method: "POST", body: JSON.stringify({ job_id: jobId }), contentType: "application/json" },
    );
    setBusy(false);
    if (result.kind === "signed_out") router.replace(result.signIn);
    else if (result.kind === "ok") setCreated(result.data);
    else if (result.code === "conflict") setElsewhere(true);
    else if (result.code === "not_found") setProblem("This job is no longer there.");
    else setProblem(messageFor(result.code));
  }

  return (
    <p className="mt-3 flex flex-wrap items-center gap-3">
      {tracked ? (
        <Link className="underline" href={applicationAddress(tracked.id)}>
          Tracked: {STATUS_LABEL[tracked.status]}
          <span className="sr-only"> ({title})</span>
        </Link>
      ) : elsewhere ? (
        <Link className="underline" href="/applications">
          You already track this job
        </Link>
      ) : (
        <button
          type="button"
          aria-label={`Track ${title}`}
          className="rounded border border-slate-500 px-3 py-1 disabled:opacity-60"
          disabled={busy}
          onClick={track}
        >
          Track
        </button>
      )}
      {problem && (
        <span role="alert" className="text-red-700">
          {problem}
        </span>
      )}
    </p>
  );
}
