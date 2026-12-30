"use client";

// The email draft: written from a template on request, edited by the user, and sent by the user
// from their own mail program. Nothing is sent from here.
import { useRouter } from "next/navigation";
import { useState } from "react";

import {
  type ApplicationDetail,
  type ApplicationStatus,
  type Draft,
  draftText,
  mailtoLink,
  MAX_DRAFT_CHARS,
} from "@/lib/applications";
import { DidYouApply, mayNotHaveApplied } from "@/components/did-you-apply";
import { Icon } from "@/components/ui/icon";
import { button, card, field } from "@/components/ui/styles";
import { callOurApi } from "@/lib/browser-api";
import { messageFor } from "@/lib/messages";

import { SaveText } from "./save-text";

interface Props {
  id: string;
  jobId: string | null; // null once the post was deleted
  title: string;
  status: ApplicationStatus;
  saved: string | null;
  applyEmail: string | null;
  onSaved: (detail: ApplicationDetail) => void;
}

export function ApplicationDraft({
  id,
  jobId,
  title,
  status,
  saved,
  applyEmail,
  onSaved,
}: Props) {
  const router = useRouter();
  const [text, setText] = useState(saved ?? "");
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useState(false); // "replace what is in the editor?"
  const [opened, setOpened] = useState(false); // "Open in mail" was pressed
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
      const unsigned = result.data.body.includes("[Your name]"); // no name in "My details"
      setMessage(`Draft written. ${unsigned ? "Replace [Your name]" : "Check it"}, then save it.`);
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
    <section aria-labelledby="draft-heading" className={`${card} p-6`}>
      <h2 id="draft-heading" className="text-lg font-semibold">
        Email draft
      </h2>
      <p className="mt-1 text-sm text-muted">
        Made from a template, not by an AI model. You send it yourself, with your CV attached.
      </p>
      <p className="mt-4 flex flex-wrap items-center gap-2">
        <button
          type="button"
          className={button.secondary}
          disabled={busy}
          onClick={() => (text.trim() ? setAsking(true) : write())}
        >
          <Icon name="file" />
          Write a draft
        </button>
        <button type="button" className={button.secondary} disabled={!text} onClick={copy}>
          Copy
        </button>
        {mailto && (
          <a className={button.secondary} href={mailto} onClick={() => setOpened(true)}>
            <Icon name="mail" />
            Open in mail
          </a>
        )}
      </p>
      {asking && (
        <div role="alert" className="mt-3 rounded-xl bg-amber-50 px-4 py-3 text-amber-950">
          <p>Replace the text in the editor with a new draft?</p>
          <p className="mt-3 flex flex-wrap gap-2">
            <button type="button" className={button.primary} onClick={write}>
              Yes, replace it
            </button>
            <button type="button" className={button.secondary} onClick={() => setAsking(false)}>
              Keep my text
            </button>
          </p>
        </div>
      )}
      {opened && mayNotHaveApplied(status) && (
        <div className="mt-3">
          <DidYouApply
            title={title}
            target={{ applicationId: id, jobId }}
            onApplied={(detail) => {
              setOpened(false);
              onSaved(detail);
            }}
            onClose={() => setOpened(false)}
          />
        </div>
      )}
      <p role="status" className="mt-2 text-sm text-muted">
        {message}
      </p>
      <textarea
        aria-labelledby="draft-heading"
        className={`${field} text-sm leading-relaxed`}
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
