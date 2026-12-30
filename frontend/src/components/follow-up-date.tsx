"use client";

// The reminder on an application's page: pick a day, change it or remove it.
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { button } from "@/components/ui/styles";
import type { ApplicationDetail } from "@/lib/applications";
import { callOurApi } from "@/lib/browser-api";
import { dayFromToday, isDue } from "@/lib/follow-up";
import { messageFor } from "@/lib/messages";
import { useLeaveWarning } from "@/lib/unsaved";

interface Props {
  id: string;
  saved: string | null;
  onSaved: (detail: ApplicationDetail) => void;
  onGone: () => void;
}

export function FollowUpDate({ id, saved, onSaved, onGone }: Props) {
  const router = useRouter();
  // null: show what is saved, so a status move that sets or removes the date shows here too.
  const [picked, setPicked] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [problem, setProblem] = useState("");
  const value = picked ?? saved ?? "";
  const changed = value !== "" && value !== saved;
  useLeaveWarning(changed);

  async function save(day: string | null) {
    setBusy(true);
    setMessage("");
    setProblem("");
    const result = await callOurApi<ApplicationDetail>(`/api/v1/applications/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ follow_up_on: day }),
      contentType: "application/json",
    });
    setBusy(false);
    if (result.kind === "signed_out") router.replace(result.signIn);
    else if (result.kind === "ok") {
      setPicked(null);
      setMessage(day ? "Reminder saved." : "Reminder removed.");
      onSaved(result.data);
    } else if (result.code === "not_found") onGone();
    else setProblem(messageFor(result.code));
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (changed) void save(value);
  }

  return (
    <form method="post" onSubmit={submit} className="mt-3">
      <div className="flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-2 text-sm font-medium">
          Follow up on
          <input
            type="date"
            className="min-h-9 rounded-full border border-line bg-white px-3 text-sm hover:border-orange-200"
            value={value}
            min={dayFromToday()} // the browser refuses an earlier day when the form is sent
            max="9999-12-31" // or a browser lets a year have six digits
            aria-describedby="follow-up-hint"
            onChange={(event) => {
              setPicked(event.target.value);
              setMessage("");
            }}
          />
        </label>
        <button type="submit" className={button.secondary} disabled={busy || !changed}>
          Save date
        </button>
        {saved && (
          <button
            type="button"
            className={button.quiet}
            disabled={busy}
            onClick={() => save(null)}
          >
            Remove reminder
          </button>
        )}
        <span role="status" className="text-sm text-muted">
          {changed ? "Not saved yet." : message}
        </span>
      </div>
      <p id="follow-up-hint" className="mt-1 text-sm text-muted">
        {isDue(saved)
          ? "This one is due: it is at the top of your applications."
          : "On that day it appears at the top of your applications. Changing the status resets it."}
      </p>
      {problem && (
        <p role="alert" className="mt-2 text-sm text-rose-800">
          {problem}
        </p>
      )}
    </form>
  );
}
