"use client";

// The "Save" row under the notes and the draft editor: counts the characters and sends the text.
import { useRouter } from "next/navigation";
import { useState } from "react";

import type { ApplicationDetail } from "@/lib/applications";
import { callOurApi } from "@/lib/browser-api";
import { messageFor } from "@/lib/messages";
import { useLeaveWarning } from "@/lib/unsaved";

interface Props {
  id: string;
  field: "notes" | "email_draft";
  what: string; // "notes" or "draft", for the words on screen
  text: string;
  saved: string | null; // what the API holds
  limit: number;
  onSaved: (detail: ApplicationDetail) => void;
}

export function SaveText({ id, field, what, text, saved, limit, onSaved }: Props) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [problem, setProblem] = useState("");
  const changed = text !== (saved ?? "");
  const tooLong = text.length > limit;
  useLeaveWarning(changed);

  async function save() {
    setBusy(true);
    setMessage("");
    setProblem("");
    const result = await callOurApi<ApplicationDetail>(`/api/v1/applications/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ [field]: text }),
      contentType: "application/json",
    });
    setBusy(false);
    if (result.kind === "signed_out") router.replace(result.signIn);
    else if (result.kind === "ok") {
      setMessage(`Saved your ${what}.`);
      onSaved(result.data);
    } else if (result.code === "not_found") setProblem("This application is no longer there.");
    else if (result.code === "invalid_input") setProblem(`The ${what} could not be saved.`);
    else setProblem(messageFor(result.code));
  }

  return (
    <div className="mt-1 flex flex-wrap items-center gap-3 text-sm">
      <button
        type="button"
        className="rounded border border-slate-500 px-3 py-1 disabled:opacity-60"
        disabled={busy || !changed || tooLong}
        onClick={save}
      >
        Save {what}
      </button>
      <span className={tooLong ? "text-red-700" : "text-slate-600"}>
        {text.length} of {limit} characters{tooLong && ": too long to save"}
      </span>
      <span role="status">{changed ? "Not saved yet." : message}</span>
      {problem && (
        <span role="alert" className="text-red-700">
          {problem}
        </span>
      )}
    </div>
  );
}
