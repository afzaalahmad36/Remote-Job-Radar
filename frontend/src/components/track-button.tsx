"use client";

// On a match or job card: start tracking the job, or show where its application stands.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Icon } from "@/components/ui/icon";
import { Pill, STATUS_TONE } from "@/components/ui/pill";
import { button, textLink } from "@/components/ui/styles";
import { applicationAddress, STATUS_LABEL, type Tracked } from "@/lib/applications";
import { callOurApi } from "@/lib/browser-api";
import { messageFor } from "@/lib/messages";

interface Props {
  jobId: string;
  title: string; // names the button for a screen reader: a list has one per card
  tracked: Tracked | null; // kept by the card: answering "Did you apply?" changes it too
  onTracked: (application: Tracked) => void;
}

export function TrackButton({ jobId, title, tracked, onTracked }: Props) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [elsewhere, setElsewhere] = useState(false); // tracked, but we were not told its id
  const [problem, setProblem] = useState("");

  async function track() {
    setBusy(true);
    setProblem("");
    const result = await callOurApi<Tracked>("/api/v1/applications", {
      method: "POST",
      body: JSON.stringify({ job_id: jobId }),
      contentType: "application/json",
    });
    setBusy(false);
    if (result.kind === "signed_out") router.replace(result.signIn);
    else if (result.kind === "ok") onTracked({ id: result.data.id, status: result.data.status });
    else if (result.code === "conflict") setElsewhere(true);
    else if (result.code === "not_found") setProblem("This job is no longer there.");
    else setProblem(messageFor(result.code, result.message)); // a limit says which and how many
  }

  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      {tracked ? (
        // The whole pill is the link, so it is big enough to tap.
        <Link
          className="inline-flex min-h-9 items-center rounded-full hover:opacity-80"
          href={applicationAddress(tracked.id)}
        >
          <Pill tone={STATUS_TONE[tracked.status]}>
            Tracked: {STATUS_LABEL[tracked.status]}
            <span className="sr-only"> ({title})</span>
          </Pill>
        </Link>
      ) : elsewhere ? (
        <Link className={`${textLink} text-sm`} href="/applications">
          You already track this job
        </Link>
      ) : (
        <button
          type="button"
          aria-label={`Track ${title}`}
          className={button.secondary}
          disabled={busy}
          onClick={track}
        >
          <Icon name="plus" />
          Track
        </button>
      )}
      {problem && (
        <span role="alert" className="text-sm text-rose-800">
          {problem}
        </span>
      )}
    </span>
  );
}
