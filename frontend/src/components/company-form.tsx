"use client";

// "Add a company": its jobs page on Greenhouse, Lever or Ashby, and which of its jobs to keep.
import { type FormEvent, useId, useState } from "react";

import { Icon } from "@/components/ui/icon";
import { button, card, field } from "@/components/ui/styles";
import { WordFields } from "@/components/word-fields";
import { BAD_WORDS, parseWords } from "@/lib/board-words";
import {
  addressProblem,
  BAD_BOARD_ADDRESS,
  MAX_NAME_CHARS,
  MAX_URL_CHARS,
  type Source,
} from "@/lib/sources";
import { useAddSource } from "@/lib/use-add-source";

const NO_WORDS = { titles: "", places: "" };

export function CompanyForm({ onAdded }: { onAdded: (source: Source) => void }) {
  const hint = useId();
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [words, setWords] = useState(NO_WORDS);
  const { add, busy, problem, setProblem } = useAddSource({
    conflict: "You already follow this company.",
    invalid_input: BAD_BOARD_ADDRESS, // the words were checked here, so it is the address
  });

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!name.trim()) return setProblem("Give the company's name.");
    if (addressProblem(url.trim())) return setProblem(BAD_BOARD_ADDRESS);
    const title_words = parseWords(words.titles);
    const location_words = parseWords(words.places);
    if (!title_words || !location_words) return setProblem(BAD_WORDS);
    const added = await add({
      type: "company_board",
      name: name.trim(),
      config: { url: url.trim(), title_words, location_words },
    });
    if (!added) return;
    setName("");
    setUrl(""); // the words stay: the next company usually wants the same ones
    onAdded(added);
  }

  return (
    <form method="post" onSubmit={submit} noValidate className={`${card} space-y-4 p-6`}>
      <h2 className="text-lg font-semibold">Add a company</h2>
      <label className="block text-sm font-medium">
        Company name
        <input
          className={field}
          maxLength={MAX_NAME_CHARS}
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
      </label>
      <label className="block text-sm font-medium">
        Jobs page address
        <input
          type="url"
          inputMode="url"
          placeholder="https://jobs.lever.co/company"
          aria-describedby={hint}
          className={field}
          maxLength={MAX_URL_CHARS}
          value={url}
          onChange={(event) => setUrl(event.target.value)}
        />
      </label>
      <p id={hint} className="text-sm text-muted">
        Its page on Greenhouse, Lever or Ashby, or any job on that page.
      </p>
      <WordFields value={words} onChange={setWords} />
      {problem && (
        <p role="alert" className="rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {problem}
        </p>
      )}
      <button type="submit" disabled={busy} className={button.primary}>
        <Icon name="plus" />
        Add company
      </button>
    </form>
  );
}
