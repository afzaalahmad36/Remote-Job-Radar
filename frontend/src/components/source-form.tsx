"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { Icon } from "@/components/ui/icon";
import { button, card, field } from "@/components/ui/styles";
import { callOurApi } from "@/lib/browser-api";
import { messageFor } from "@/lib/messages";
import {
  addressProblem,
  BAD_ADDRESS,
  MAX_NAME_CHARS,
  MAX_URL_CHARS,
  type Source,
} from "@/lib/sources";

function addProblem(code: string | null, message?: string): string {
  if (code === "conflict") return "You already have a feed with this address.";
  if (code === "invalid_input") return BAD_ADDRESS;
  return messageFor(code, message); // "quota_exceeded" arrives with the API's sentence
}

export function SourceForm({ onAdded }: { onAdded: (source: Source) => void }) {
  const router = useRouter();
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!name.trim()) return setProblem("Give the feed a name.");
    const wrong = addressProblem(url.trim());
    if (wrong) return setProblem(wrong);
    setBusy(true);
    setProblem("");
    const result = await callOurApi<Source>("/api/v1/sources", {
      method: "POST",
      body: JSON.stringify({ type: "rss", name: name.trim(), config: { url: url.trim() } }),
      contentType: "application/json",
    });
    setBusy(false);
    if (result.kind === "signed_out") router.replace(result.signIn);
    else if (result.kind === "error") setProblem(addProblem(result.code, result.message));
    else {
      setName("");
      setUrl("");
      onAdded(result.data);
    }
  }

  return (
    <form method="post" onSubmit={submit} noValidate className={`${card} space-y-4 p-6`}>
      <h2 className="text-lg font-semibold">Add an RSS feed</h2>
      <label className="block text-sm font-medium">
        Name
        <input
          className={field}
          maxLength={MAX_NAME_CHARS}
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
      </label>
      <label className="block text-sm font-medium">
        Feed address
        <input
          type="url"
          inputMode="url"
          placeholder="https://example.com/jobs.rss"
          className={field}
          maxLength={MAX_URL_CHARS}
          value={url}
          onChange={(event) => setUrl(event.target.value)}
        />
      </label>
      {problem && (
        <p role="alert" className="rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {problem}
        </p>
      )}
      <button type="submit" disabled={busy} className={button.primary}>
        <Icon name="plus" />
        Add feed
      </button>
    </form>
  );
}
