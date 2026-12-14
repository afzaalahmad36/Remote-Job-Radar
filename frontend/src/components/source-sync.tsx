"use client";

// "Sync now": the API only queues the sync, so we look at the source until its result shows.
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Icon } from "@/components/ui/icon";
import { button } from "@/components/ui/styles";
import { callOurApi } from "@/lib/browser-api";
import { messageFor } from "@/lib/messages";
import { leftPostsOut, type Source } from "@/lib/sources";

export const SYNC_CHECK_MS = 3_000;
export const SYNC_CHECKS = 20; // about a minute

const NO_RESULT =
  "No new result yet. A sync that fails the same way as before looks like this too.";

type State =
  | { step: "idle" }
  | { step: "asking" }
  | { step: "waiting"; before: Source; round: number }
  | { step: "done"; message: string; again?: Source };

/** A successful sync moves `last_synced_at`; a new kind of failure changes `last_error`. */
function finished(before: Source, now: Source): string | null {
  if (now.last_synced_at !== before.last_synced_at) {
    // The feed was read, but the user's limit of stored posts was reached: say so here, because
    // "new posts appear" would be wrong.
    return leftPostsOut(now)
      ? "Synced, but some new posts were not stored: your limit of stored posts is reached."
      : "Synced. New posts appear under Jobs.";
  }
  if (now.last_error && now.last_error !== before.last_error) return "The sync failed.";
  return null;
}

export function SourceSync({
  source,
  onChange,
}: {
  source: Source;
  onChange: (source: Source) => void;
}) {
  const router = useRouter();
  const [state, setState] = useState<State>({ step: "idle" });

  useEffect(() => {
    if (state.step !== "waiting") return;
    const { before } = state;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;

    async function look(count: number) {
      const result = await callOurApi<Source>(`/api/v1/sources/${before.id}`, {
        signal: controller.signal,
      });
      if (controller.signal.aborted) return;
      if (result.kind === "signed_out") return router.replace(result.signIn);
      if (result.kind === "error") {
        return setState({ step: "done", message: messageFor(result.code), again: before });
      }
      const message = finished(before, result.data);
      if (message) {
        onChange(result.data);
        setState({ step: "done", message });
      } else if (count >= SYNC_CHECKS) {
        setState({ step: "done", message: NO_RESULT, again: before });
      } else schedule(count + 1);
    }
    function schedule(count: number) {
      timer = setTimeout(() => void look(count).catch(() => undefined), SYNC_CHECK_MS);
    }

    schedule(1);
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [state, router, onChange]);

  async function sync() {
    setState({ step: "asking" });
    const result = await callOurApi(`/api/v1/sources/${source.id}/sync`, { method: "POST" });
    if (result.kind === "signed_out") router.replace(result.signIn);
    else if (result.kind === "error") setState({ step: "done", message: messageFor(result.code) });
    else setState({ step: "waiting", before: source, round: 0 });
  }

  const busy = state.step === "asking" || state.step === "waiting";
  return (
    <>
      <button type="button" className={button.secondary} disabled={busy} onClick={sync}>
        <Icon name="refresh" className={`size-4 ${busy ? "animate-spin" : ""}`} />
        Sync now
      </button>
      {/* Always there, so that a screen reader hears it change; it takes no room while empty. */}
      <span
        role="status"
        className={state.step === "idle" ? "sr-only" : "order-last basis-full text-sm text-muted"}
      >
        {busy && "Syncing…"}
        {state.step === "done" && (
          <>
            {state.message}{" "}
            {state.again && (
              <button
                type="button"
                className="font-semibold text-orange-800 underline underline-offset-2"
                onClick={() => setState({ step: "waiting", before: state.again!, round: 1 })}
              >
                Check again
              </button>
            )}
          </>
        )}
      </span>
    </>
  );
}
