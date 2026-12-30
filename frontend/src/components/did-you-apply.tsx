"use client";

// Asked after an apply link was opened: applying happens on another site, so only the user knows.
// Nothing is marked as applied without their "Yes". Until they answer, this browser remembers the
// question, and the Applications page asks it again.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { button, textLink } from "@/components/ui/styles";
import type { ApplicationDetail, ApplicationStatus } from "@/lib/applications";
import { forgetApplyClicks, rememberApplyClick } from "@/lib/apply-clicks";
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

/** Tracked already (we were not told its id), or the job is gone. */
const NO_USE_ASKING: (string | null)[] = ["conflict", "not_found"];

interface Props {
  title: string; // names the question for a screen reader: a list may show several
  // Tracked already (`jobId` null once the post was deleted), or not yet.
  target: { applicationId: string; jobId: string | null } | { jobId: string };
  openedOn?: string; // in a list of earlier clicks: the day, shown with the title
  onApplied: (detail: ApplicationDetail) => void;
  onClose: () => void;
}

export function DidYouApply({ title, target, openedOn, onApplied, onClose }: Props) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [elsewhere, setElsewhere] = useState(false); // tracked, but we were not told its id
  const [problem, setProblem] = useState("");
  // Remembered by the job, so a card and the application's page mean the same question.
  const { kind, id: clickId } =
    "applicationId" in target && target.jobId === null
      ? { kind: "application" as const, id: target.applicationId }
      : { kind: "job" as const, id: target.jobId! };

  useEffect(() => rememberApplyClick({ kind, id: clickId, title }), [kind, clickId, title]);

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
    // Answered, or a question that can never be answered from here: do not ask again.
    if (result.kind === "ok" || (result.kind === "error" && NO_USE_ASKING.includes(result.code)))
      forgetApplyClicks([clickId]);
    if (result.kind === "signed_out") router.replace(result.signIn);
    else if (result.kind === "ok") onApplied(result.data);
    else if (result.code === "conflict") setElsewhere(true);
    else if (result.code === "not_found") setProblem("This job is no longer there.");
    else setProblem(messageFor(result.code, result.message)); // a limit says which and how many
  }

  function notYet() {
    forgetApplyClicks([clickId]);
    onClose();
  }

  return (
    <div
      role="group"
      aria-label={`Did you apply? ${title}`}
      className="w-full rounded-xl bg-amber-50 px-4 py-3 text-sm text-amber-950"
    >
      {openedOn === undefined ? (
        <p role="status" className="font-semibold">
          Did you apply?
        </p>
      ) : (
        <p className="break-words">
          <span className="font-semibold">{title}</span>
          {openedOn && ` · opened ${openedOn}`}
        </p>
      )}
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
          <button type="button" className={button.secondary} disabled={busy} onClick={notYet}>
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
