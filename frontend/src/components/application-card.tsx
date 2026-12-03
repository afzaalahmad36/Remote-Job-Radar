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
  const { score } = application;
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
    <article aria-label={title} className="rounded border border-slate-300 bg-white p-3">
      <h3 className="font-semibold break-words">
        <Link className="inline-block py-0.5 underline" href={applicationAddress(application.id)}>
          {title}
        </Link>
      </h3>
      {company && <p className="text-sm break-words text-slate-700">{company}</p>}
      <p className="mt-1 text-sm break-words text-slate-700">
        {deleted ?? (score === null ? "Not scored" : `Match score ${score}`)}
        {saved.length > 0 && ` · ${saved.join(" and ")} saved`}
      </p>
      <label className="mt-2 flex items-center gap-2 text-sm">
        Move to
        <select
          aria-label={`Move ${title} to`}
          className="min-w-0 flex-1 rounded border border-slate-400 bg-white px-1 py-1 disabled:opacity-60"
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
        <p role="alert" className="mt-2 text-sm text-red-700">
          {problem}
        </p>
      )}
    </article>
  );
}
