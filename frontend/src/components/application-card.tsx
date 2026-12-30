"use client";

// One card of the board. Everything from the post is shown as plain text (React escapes it).
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import {
  type Application,
  applicationAddress,
  type ApplicationStatus,
  postOf,
  STATUS_LABEL,
  STATUS_ORDER,
} from "@/lib/applications";
import { callOurApi } from "@/lib/browser-api";
import { dayText, isDue } from "@/lib/follow-up";
import { messageFor } from "@/lib/messages";

interface Props {
  application: Application;
  onMoved: (title: string, status: ApplicationStatus) => void;
  onGone: () => void; // it no longer exists, for example removed in another tab
}

export function ApplicationCard({ application, onMoved, onGone }: Props) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const { score, follow_up_on: followUp } = application;
  const { title, company, deleted } = postOf(application);
  const saved = [application.has_notes && "Notes", application.has_draft && "Draft"].filter(
    Boolean,
  );

  async function move(status: ApplicationStatus) {
    setBusy(true);
    setProblem("");
    const result = await callOurApi<unknown>(`/api/v1/applications/${application.id}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
      contentType: "application/json",
    });
    setBusy(false);
    if (result.kind === "signed_out") router.replace(result.signIn);
    else if (result.kind === "ok") onMoved(title, status);
    else if (result.code === "not_found") onGone();
    else setProblem(messageFor(result.code));
  }

  return (
    <article
      aria-label={title}
      className="rounded-xl border border-line bg-white p-3.5 shadow-card transition hover:shadow-lift"
    >
      <h3 className="leading-snug font-semibold break-words">
        <Link
          className="inline-block py-0.5 decoration-orange-300 underline-offset-2 hover:text-orange-800 hover:underline"
          href={applicationAddress(application.id)}
        >
          {title}
        </Link>
      </h3>
      {company && <p className="text-sm break-words text-muted">{company}</p>}
      <p className="mt-1.5 text-xs break-words text-muted">
        {deleted ?? (score === null ? "Not scored" : `Match score ${score}`)}
        {saved.length > 0 && ` · ${saved.join(" and ")} saved`}
      </p>
      {followUp && (
        <p
          className={`mt-1 text-xs font-medium ${isDue(followUp) ? "text-amber-800" : "text-muted"}`}
        >
          {isDue(followUp) ? "Follow-up due" : "Follow up on"} {dayText(followUp)}
        </p>
      )}
      {/* The label sits above the menu, so the menu gets the card's full width. */}
      <label className="mt-3 flex flex-col gap-1 text-xs font-medium text-muted">
        Move to
        <select
          aria-label={`Move ${title} to`}
          className="min-h-8 w-full rounded-lg border border-line bg-white px-2 text-sm text-ink hover:border-orange-200 disabled:opacity-60"
          value={application.status}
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
      {problem && (
        <p role="alert" className="mt-2 text-sm text-rose-800">
          {problem}
        </p>
      )}
    </article>
  );
}
