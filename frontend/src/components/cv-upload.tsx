"use client";

// Choosing a file and sending it. The file stays in the browser's memory until it is sent as the
// raw request body, so its name is never sent.
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { callOurApi } from "@/lib/browser-api";
import type { components } from "@/lib/api/schema";
import { messageFor } from "@/lib/messages";

export type Cv = components["schemas"]["CvRead"];

export const MAX_CV_BYTES = 2 * 1024 * 1024;
const TOO_LARGE = "The file is larger than 2 MB.";

/** The API decides the format from the content, so an unusual type is simply "some bytes". */
function contentTypeOf(file: File): string {
  const known = file.type === "application/pdf" || file.type === "text/plain";
  return known ? file.type : "application/octet-stream";
}

/** Our words for an upload that failed. The API's own message is the most precise one. */
function uploadProblem(code: string | null, message: string | undefined): string {
  if (message) return message;
  if (code === "too_large") return TOO_LARGE;
  if (code === "unsupported_type") return "Upload a PDF or a plain text file.";
  return messageFor(code);
}

interface Props {
  replacing: boolean; // a CV is already stored
  onSaved: (cv: Cv) => void;
}

export function CvUpload({ replacing, onSaved }: Props) {
  const router = useRouter();
  const [file, setFile] = useState<File | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  async function send(form: HTMLFormElement, chosen: File) {
    setConfirming(false);
    setBusy(true);
    const result = await callOurApi<Cv>("/api/v1/cv", {
      method: "PUT",
      body: chosen,
      contentType: contentTypeOf(chosen),
    });
    setBusy(false);
    if (result.kind === "signed_out") router.replace(result.signIn);
    else if (result.kind === "error") setProblem(uploadProblem(result.code, result.message));
    else {
      form.reset();
      setFile(null);
      onSaved(result.data);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) return setProblem("Choose a file first.");
    if (file.size > MAX_CV_BYTES) return setProblem(TOO_LARGE); // no need to send it
    setProblem("");
    // Replacing cannot be undone, so it takes a second click.
    if (replacing && !confirming) return setConfirming(true);
    void send(event.currentTarget, file);
  }

  return (
    <form method="post" onSubmit={submit} className="space-y-3">
      <label className="block">
        {replacing ? "Replace your CV" : "Your CV"} (PDF or plain text, up to 2 MB)
        <input
          type="file"
          name="cv"
          accept=".pdf,.txt,application/pdf,text/plain"
          // Tailwind removes the browser's button look: without these it reads as plain text.
          className="mt-1 block w-full file:mr-3 file:cursor-pointer file:rounded file:border file:border-slate-400 file:px-3 file:py-1"
          onChange={(event) => {
            setFile(event.target.files?.[0] ?? null);
            setConfirming(false);
            setProblem("");
          }}
        />
      </label>
      {confirming && (
        <p role="alert" className="rounded bg-amber-100 px-3 py-2">
          This replaces your stored CV. Skills you edited are discarded and read again from the new
          one.
        </p>
      )}
      {problem && (
        <p role="alert" className="text-red-700">
          {problem}
        </p>
      )}
      <div className="flex gap-3">
        <button
          type="submit"
          disabled={busy}
          className="rounded bg-slate-900 px-3 py-1.5 text-white disabled:opacity-60"
        >
          {confirming ? "Yes, replace it" : "Upload"}
        </button>
        {confirming && (
          <button type="button" className="underline" onClick={() => setConfirming(false)}>
            Cancel
          </button>
        )}
      </div>
      {busy && <p role="status">Reading your CV…</p>}
    </form>
  );
}
