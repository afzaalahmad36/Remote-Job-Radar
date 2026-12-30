"use client";

// The bottom of a match or job card: track the job, the ways to apply, and "Did you apply?" once
// one of them was opened. It holds what changed since the list was loaded, so both agree.
import { useState } from "react";

import { DidYouApply, mayNotHaveApplied } from "@/components/did-you-apply";
import { TrackButton } from "@/components/track-button";
import { ApplyLinks } from "@/components/ui/apply-links";
import type { ApplicationStatus, Tracked } from "@/lib/applications";

interface Props {
  job: { id: string; apply_url: string | null; apply_email: string | null; post_url: string | null };
  title: string;
  applicationId?: string | null; // set when the job is tracked already
  status?: ApplicationStatus | null;
}

export function JobActions({ job, title, applicationId, status }: Props) {
  const [changed, setChanged] = useState<Tracked | null>(null);
  const [asking, setAsking] = useState(false);
  const known = applicationId && status ? { id: applicationId, status } : null;
  const tracked = changed ?? known;

  return (
    <>
      <div className="ml-auto flex flex-wrap items-center justify-end gap-2">
        <TrackButton jobId={job.id} title={title} tracked={tracked} onTracked={setChanged} />
        <ApplyLinks
          url={job.apply_url}
          email={job.apply_email}
          postUrl={job.post_url}
          onApply={() => setAsking(true)}
        />
      </div>
      {asking && mayNotHaveApplied(tracked?.status) && (
        <DidYouApply
          title={title}
          target={tracked ? { applicationId: tracked.id, jobId: job.id } : { jobId: job.id }}
          onApplied={(detail) => {
            setChanged({ id: detail.id, status: detail.status });
            setAsking(false);
          }}
          onClose={() => setAsking(false)}
        />
      )}
    </>
  );
}
