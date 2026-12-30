"use client";

// One feed or company. Its name, address and error message are shown as plain text.
import { useRouter } from "next/navigation";
import { useState } from "react";

import { BoardWords } from "@/components/board-words";
import { SourceSync } from "@/components/source-sync";
import { Icon } from "@/components/ui/icon";
import { Pill } from "@/components/ui/pill";
import { button, card } from "@/components/ui/styles";
import { callOurApi } from "@/lib/browser-api";
import { messageFor } from "@/lib/messages";
import { feedAddress, leftPostsOut, type Source, syncTime } from "@/lib/sources";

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
  const isCompany = source.type === "company_board";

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
    <article className={`${card} p-5`}>
      <div className="flex items-start gap-4">
        <span
          aria-hidden="true"
          className="grid size-11 shrink-0 place-items-center rounded-xl bg-orange-50 text-orange-700"
        >
          <Icon name={isCompany ? "building" : "feed"} className="size-5" />
        </span>
        <div className="min-w-0 flex-1">
          <h3 className="text-lg leading-snug font-semibold break-words">{source.name}</h3>
          <p className="text-sm break-all text-muted">{feedAddress(source)}</p>
        </div>
        <Pill tone={source.is_active ? "green" : "stone"}>
          {source.is_active ? "Active" : "Paused"}
        </Pill>
      </div>
      <p className="mt-4 text-sm text-muted">
        {source.is_active ? "Synced automatically" : "Paused: not synced automatically"} · Last
        synced: {syncTime(source.last_synced_at)}
      </p>
      {source.last_error &&
        (leftPostsOut(source) ? (
          // Not a failure: the feed was read, but some posts were not stored.
          <p
            role="status"
            className="mt-2 rounded-xl bg-amber-50 px-3 py-2 text-sm break-words text-amber-900"
          >
            {source.last_error}
          </p>
        ) : (
          <p className="mt-2 rounded-xl bg-rose-50 px-3 py-2 text-sm break-words text-rose-800">
            Last sync failed: {source.last_error}
          </p>
        ))}
      {isCompany && <BoardWords source={source} onChange={onChange} />}
      <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-line pt-4">
        <button
          type="button"
          className={button.secondary}
          disabled={busy}
          onClick={() => setActive(!source.is_active)}
        >
          {source.is_active ? "Pause" : "Resume"}
        </button>
        <SourceSync source={source} onChange={onChange} />
        <button
          type="button"
          className={`${button.quiet} ml-auto text-rose-700 hover:bg-rose-50 hover:text-rose-800`}
          onClick={() => setConfirming(true)}
        >
          Delete
        </button>
      </div>
      {confirming && (
        <div role="alert" className="mt-4 rounded-xl bg-amber-50 px-4 py-3 text-amber-950">
          <p>
            Delete this {isCompany ? "company" : "feed"}? Its jobs and their scores are deleted. Applications you track stay on
            your board with the title, company and apply contact, but the post text is gone. Pausing
            keeps everything.
          </p>
          <p className="mt-3 flex flex-wrap gap-2">
            <button
              type="button"
              className={`${button.primary} bg-rose-700 hover:bg-rose-800`}
              disabled={busy}
              onClick={remove}
            >
              Yes, delete it
            </button>
            {source.is_active && (
              <button
                type="button"
                className={button.secondary}
                disabled={busy}
                onClick={() => setActive(false)}
              >
                Pause instead
              </button>
            )}
            <button type="button" className={button.secondary} onClick={() => setConfirming(false)}>
              Keep it
            </button>
          </p>
        </div>
      )}
      {problem && (
        <p role="alert" className="mt-3 text-sm text-rose-800">
          {problem}
        </p>
      )}
    </article>
  );
}
