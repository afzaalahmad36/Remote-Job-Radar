"use client";

// The email draft: written from a template on request, edited by the user, and sent by the user
// from their own mail program. Nothing is sent from here.
import { useRouter } from "next/navigation";
import { useState } from "react";

import {
  type ApplicationDetail,
  type Draft,
  draftText,
  mailtoLink,
  MAX_DRAFT_CHARS,
} from "@/lib/applications";
import { callOurApi } from "@/lib/browser-api";
import { messageFor } from "@/lib/messages";

import { SaveText } from "./save-text";

interface Props {
  id: string;
  saved: string | null;
  applyEmail: string | null;
  onSaved: (detail: ApplicationDetail) => void;
}

export function ApplicationDraft({ id, saved, applyEmail, onSaved }: Props) {
  const router = useRouter();
  const [text, setText] = useState(saved ?? "");
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useState(false); // "replace what is in the editor?"
  const [message, setMessage] = useState("");
  const mailto = text.trim() ? mailtoLink(applyEmail, text) : null;

  async function write() {
    setAsking(false);
    setBusy(true);
    setMessage("");
    const result = await callOurApi<Draft>(`/api/v1/applications/${id}/draft`, { method: "POST" });
    setBusy(false);
    if (result.kind === "signed_out") router.replace(result.signIn);
    else if (result.kind === "ok") {
      setText(draftText(result.data));
      setMessage("Draft written. Replace [Your name], then save it.");
    } else setMessage(messageFor(result.code));
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setMessage("Copied.");
    } catch {
      setMessage("Copying did not work. Select the text and copy it yourself.");
    }
  }

  return (
    <section aria-labelledby="draft-heading">
      <h2 id="draft-heading" className="text-lg font-semibold">
        Email draft
      </h2>
      <p className="mt-1 text-sm text-slate-700">
        Made from a template, not by an AI model. You send it yourself, with your CV attached.
      </p>
      <p className="mt-2 flex flex-wrap items-center gap-4">
        <button
          type="button"
          className="underline disabled:opacity-60"
          disabled={busy}
          onClick={() => (text.trim() ? setAsking(true) : write())}
        >
          Write a draft
        </button>
        <button
          type="button"
          className="underline disabled:opacity-60"
          disabled={!text}
          onClick={copy}
        >
          Copy
        </button>
        {mailto && (
          <a className="underline" href={mailto}>
            Open in mail
          </a>
        )}
      </p>
      {asking && (
        <div role="alert" className="mt-2 rounded bg-amber-100 px-3 py-2">
          <p>Replace the text in the editor with a new draft?</p>
          <p className="mt-2 flex gap-4">
            <button type="button" className="underline" onClick={write}>
              Yes, replace it
            </button>
            <button type="button" className="underline" onClick={() => setAsking(false)}>
              Keep my text
            </button>
          </p>
        </div>
      )}
      <p role="status" className="mt-1 text-sm">
        {message}
      </p>
      <textarea
        aria-labelledby="draft-heading"
        className="mt-1 w-full rounded border border-slate-400 p-2"
        rows={14}
        value={text}
        onChange={(event) => {
          setText(event.target.value);
          setMessage("");
        }}
      />
      <SaveText
        id={id}
        field="email_draft"
        what="draft"
        text={text}
        saved={saved}
        limit={MAX_DRAFT_CHARS}
        onSaved={(detail) => {
          setText(detail.email_draft ?? "");
          onSaved(detail);
        }}
      />
    </section>
  );
}
