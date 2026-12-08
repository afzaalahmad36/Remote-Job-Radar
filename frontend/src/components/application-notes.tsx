"use client";

// The user's own notes about one application.
import { useState } from "react";

import { card, field } from "@/components/ui/styles";
import { type ApplicationDetail, MAX_NOTES_CHARS } from "@/lib/applications";

import { SaveText } from "./save-text";

interface Props {
  id: string;
  saved: string | null;
  onSaved: (detail: ApplicationDetail) => void;
}

export function ApplicationNotes({ id, saved, onSaved }: Props) {
  const [text, setText] = useState(saved ?? "");
  return (
    <section aria-labelledby="notes-heading" className={`${card} p-6`}>
      <h2 id="notes-heading" className="text-lg font-semibold">
        Notes
      </h2>
      <textarea
        aria-labelledby="notes-heading"
        className={`${field} mt-3`}
        rows={5}
        value={text}
        onChange={(event) => setText(event.target.value)}
      />
      <SaveText
        id={id}
        field="notes"
        what="notes"
        text={text}
        saved={saved}
        limit={MAX_NOTES_CHARS}
        onSaved={(detail) => {
          setText(detail.notes ?? "");
          onSaved(detail);
        }}
      />
    </section>
  );
}
