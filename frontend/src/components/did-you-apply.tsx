"use client";

// Asked after an apply link was opened: applying happens on another site, so only the user knows.
// Nothing is marked as applied without their "Yes".
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { button, textLink } from "@/components/ui/styles";
import type { ApplicationDetail, ApplicationStatus } from "@/lib/applications";
import { callOurApi } from "@/lib/browser-api";
import { messageFor } from "@/lib/messages";

/** Worth asking: the job is not tracked, or only shortlisted. */
export const mayNotHaveApplied = (status?: ApplicationStatus | null): boolean =>
  !status || status === "shortlisted";

const send = (method: "POST" | "PATCH", body: object) => ({
  method,
  body: JSON.stringify(body),
  contentType: "application/json",
});

/** Move a tracked job to Applied, unless it was moved further meanwhile (in another tab). */
async function moveToApplied(id: string) {
  const path = `/api/v1/applications/${id}` as const;
  const now = await callOurApi<ApplicationDetail>(path);
  if (now.kind !== "ok" || !mayNotHaveApplied(now.data.status)) return now;
  return callOurApi<ApplicationDetail>(path, send("PATCH", { status: "applied" }));
}

interface Props {
  title: string; // names the question for a screen reader: a list may show several
  target: { applicationId: string } | { jobId: string }; // tracked already, or not yet
  onApplied: (detail: ApplicationDetail) => void;
  onClose: () => void;
}

export function DidYouApply({ title, target, onApplied, onClose }: Props) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [elsewhere, setElsewhere] = useState(false); // tracked, but we were not told its id
  const [problem, setProblem] = useState("");

  // The answer removes the button that has the keyboard focus: give it back to the apply link.
  useEffect(() => {
    const opener = document.activeElement;
    return () => {
      const lost = document.activeElement === null || document.activeElement === document.body;
      if (lost && opener instanceof HTMLElement) opener.focus();
    };
  }, []);

  async function yes() {
    setBusy(true);
    setProblem("");
    const result =
      "applicationId" in target
        ? await moveToApplied(target.applicationId)
        : await callOurApi<ApplicationDetail>(
            "/api/v1/applications",
            send("POST", { job_id: target.jobId, status: "applied" }),
          );
    setBusy(false);
    if (result.kind === "signed_out") router.replace(result.signIn);
    else if (result.kind === "ok") onApplied(result.data);
    else if (result.code === "conflict") setElsewhere(true);
    else if (result.code === "not_found") setProblem("This job is no longer there.");
    else setProblem(messageFor(result.code, result.message)); // a limit says which and how many
  }

  return (
    <div
      role="group"
      aria-label={`Did you apply? ${title}`}
      className="w-full rounded-xl bg-amber-50 px-4 py-3 text-sm text-amber-950"
    >
      <p role="status" className="font-semibold">
        Did you apply?
      </p>
      {elsewhere ? (
        <p className="mt-1">
          You already track this job. Move it on{" "}
          <Link className={textLink} href="/applications">
            your applications board
          </Link>
          .
        </p>
      ) : (
        <p className="mt-2 flex flex-wrap gap-2">
          <button type="button" className={button.primary} disabled={busy} onClick={yes}>
            Yes, I applied
          </button>
          <button type="button" className={button.secondary} disabled={busy} onClick={onClose}>
            Not yet
          </button>
        </p>
      )}
      {problem && (
        <p role="alert" className="mt-2 text-rose-800">
          {problem}
        </p>
      )}
    </div>
  );
}
