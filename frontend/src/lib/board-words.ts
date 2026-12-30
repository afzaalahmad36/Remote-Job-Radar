// The words that choose which of a company's jobs are kept. They are typed as one line, separated
// by commas; the API stores two lists (app/schemas/source.py, CompanyBoardConfig).
import type { Source } from "@/lib/sources";

// The API's limits.
export const MAX_WORDS = 20;
export const MAX_WORD_CHARS = 50;

export const WORDS_HINT =
  "Separate them with commas. A job needs one title word and one location word; leave a box empty to keep every title or every place.";
export const BAD_WORDS = `Use at most ${MAX_WORDS} entries of ${MAX_WORD_CHARS} characters in each box, each with a letter or a digit.`;

type WordList = "title_words" | "location_words";

/** The words a company's source has now. `config` is any JSON, so its shape is checked. */
export function boardWords(source: Pick<Source, "config">, list: WordList): string[] {
  const words = source.config[list];
  return Array.isArray(words) ? words.filter((word) => typeof word === "string") : [];
}

export const joinWords = (words: string[]): string => words.join(", ");

/** What was typed, as a list; null when the API would refuse it. */
export function parseWords(typed: string): string[] | null {
  const words = typed
    .split(",")
    .map((word) => word.trim().replace(/\s+/g, " "))
    .filter(Boolean);
  const fits = (word: string) => [...word].length <= MAX_WORD_CHARS && /[\p{L}\p{N}]/u.test(word);
  return words.length <= MAX_WORDS && words.every(fits) ? words : null;
}

/** The same, but a list nobody touched stays exactly as it was (the API allows commas in a word). */
export function editedWords(typed: string, before: string[]): string[] | null {
  return typed === joinWords(before) ? before : parseWords(typed);
}
