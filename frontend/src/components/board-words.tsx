"use client";

// On a company's card: which of its jobs are kept, and a form to change that.
import { useRouter } from "next/navigation";
import { type FormEvent, useRef, useState } from "react";

import { button, toggle } from "@/components/ui/styles";
import { WordFields } from "@/components/word-fields";
import { BAD_WORDS, boardWords, editedWords, joinWords } from "@/lib/board-words";
import { callOurApi } from "@/lib/browser-api";
import { messageFor } from "@/lib/messages";
import type { Source } from "@/lib/sources";

interface Props {
  source: Source;
  onChange: (source: Source) => void;
}

function Editor({ source, onChange, onClose }: Props & { onClose: (saved: boolean) => void }) {
  const router = useRouter();
  // As they were when the form opened: a sync that ends meanwhile must not change the comparison.
  const [before] = useState({
    titles: boardWords(source, "title_words"),
    places: boardWords(source, "location_words"),
  });
  const [words, setWords] = useState({
    titles: joinWords(before.titles),
    places: joinWords(before.places),
  });
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const title_words = editedWords(words.titles, before.titles);
    const location_words = editedWords(words.places, before.places);
    if (!title_words || !location_words) return setProblem(BAD_WORDS);
    setBusy(true);
    setProblem("");
    const result = await callOurApi<Source>(`/api/v1/sources/${source.id}`, {
      method: "PATCH",
      // The API replaces the whole config, so the address goes with the words.
      body: JSON.stringify({ config: { url: source.config.url, title_words, location_words } }),
      contentType: "application/json",
    });
    setBusy(false);
    if (result.kind === "signed_out") router.replace(result.signIn);
    else if (result.kind === "error") {
      setProblem(result.code === "invalid_input" ? BAD_WORDS : messageFor(result.code));
    } else {
      onChange(result.data);
      onClose(true);
    }
  }

  return (
    <form
      method="post"
      onSubmit={save}
      noValidate
      aria-label={`Words for ${source.name}`}
      className="mt-3 space-y-4 rounded-xl bg-canvas p-4"
    >
      <WordFields value={words} onChange={setWords} />
      {problem && (
        <p role="alert" className="text-sm text-rose-800">
          {problem}
        </p>
      )}
      <p className="flex flex-wrap gap-2">
        <button type="submit" disabled={busy} className={button.primary}>
          Save words
        </button>
        <button type="button" className={button.secondary} onClick={() => onClose(false)}>
          Cancel
        </button>
      </p>
    </form>
  );
}

export function BoardWords({ source, onChange }: Props) {
  const [editing, setEditing] = useState(false);
  const [saved, setSaved] = useState(false);
  const opener = useRef<HTMLButtonElement>(null);
  const titles = boardWords(source, "title_words");
  const places = boardWords(source, "location_words");

  return (
    <div className="mt-4 text-sm">
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
        <dt className="text-muted">Job titles</dt>
        <dd className="break-words">{joinWords(titles) || "All"}</dd>
        <dt className="text-muted">Locations</dt>
        <dd className="break-words">{joinWords(places) || "All"}</dd>
      </dl>
      <button
        ref={opener}
        type="button"
        aria-expanded={editing}
        className={toggle}
        onClick={() => {
          setEditing(!editing);
          setSaved(false);
        }}
      >
        Change words
      </button>
      {/* Always there, so that a screen reader hears it change. */}
      <p role="status" className={saved ? "text-emerald-800" : "sr-only"}>
        {saved && "Words saved. The next sync uses them; jobs already collected stay."}
      </p>
      {editing && (
        <Editor
          source={source}
          onChange={onChange}
          onClose={(done) => {
            setEditing(false);
            setSaved(done);
            opener.current?.focus(); // the form, and the button just pressed in it, are gone
          }}
        />
      )}
    </div>
  );
}
