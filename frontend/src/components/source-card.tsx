"use client";

// One feed. Its name, address and error message are shown as plain text.
import { useRouter } from "next/navigation";
import { useState } from "react";

import { SourceSync } from "@/components/source-sync";
import { callOurApi } from "@/lib/browser-api";
import { messageFor } from "@/lib/messages";
import { feedAddress, type Source, syncTime } from "@/lib/sources";

interface Props {
  source: Source;
  onChange: (source: Source) => void; // must be stable: the sync waits on it
  onDeleted: (id: string) => void;
}

export function SourceCard({ source, onChange, onDeleted }: Props) {
  const router = useRouter();
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  async function setActive(active: boolean) {
    setBusy(true);
    setProblem("");
    const result = await callOurApi<Source>(`/api/v1/sources/${source.id}`, {
      method: "PATCH",
      body: JSON.stringify({ is_active: active }),
      contentType: "application/json",
    });
    setBusy(false);
    if (result.kind === "signed_out") router.replace(result.signIn);
    else if (result.kind === "error") setProblem(messageFor(result.code));
    else {
      setConfirming(false);
      onChange(result.data);
    }
  }

  async function remove() {
    setBusy(true);
    setProblem("");
    const result = await callOurApi<void>(`/api/v1/sources/${source.id}`, { method: "DELETE" });
    setBusy(false);
    if (result.kind === "signed_out") router.replace(result.signIn);
    // "not_found": already gone, for example deleted in another tab.
    else if (result.kind === "ok" || result.code === "not_found") onDeleted(source.id);
    else setProblem(messageFor(result.code));
  }

  return (
    <article className="rounded border border-slate-300 p-4">
      <h3 className="text-lg font-semibold break-words">{source.name}</h3>
      <p className="text-sm break-all text-slate-700">{feedAddress(source)}</p>
      <p className="mt-1 text-sm">
        {source.is_active ? "Synced automatically" : "Paused: not synced automatically"} · Last
        synced: {syncTime(source.last_synced_at)}
      </p>
      {source.last_error && (
        <p className="mt-1 text-sm break-words text-red-700">
          Last sync failed: {source.last_error}
        </p>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-4">
        <button
          type="button"
          className="underline disabled:opacity-60"
          disabled={busy}
          onClick={() => setActive(!source.is_active)}
        >
          {source.is_active ? "Pause" : "Resume"}
        </button>
        <SourceSync source={source} onChange={onChange} />
        <button
          type="button"
          className="text-red-700 underline"
          onClick={() => setConfirming(true)}
        >
          Delete
        </button>
      </div>
      {confirming && (
        <div role="alert" className="mt-3 rounded bg-amber-100 px-3 py-2">
          <p>
            Delete this feed? Its jobs and their scores are deleted. Applications you track stay on
            your board with the title, company and apply contact, but the post text is gone. Pausing
            keeps everything.
          </p>
          <p className="mt-2 flex flex-wrap gap-4">
            <button type="button" className="underline" disabled={busy} onClick={remove}>
              Yes, delete it
            </button>
            {source.is_active && (
              <button
                type="button"
                className="underline"
                disabled={busy}
                onClick={() => setActive(false)}
              >
                Pause instead
              </button>
            )}
            <button type="button" className="underline" onClick={() => setConfirming(false)}>
              Keep it
            </button>
          </p>
        </div>
      )}
      {problem && (
        <p role="alert" className="mt-2 text-red-700">
          {problem}
        </p>
      )}
    </article>
  );
}
