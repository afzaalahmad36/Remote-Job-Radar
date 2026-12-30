// The two boxes for a company's words: used when adding a company and when changing its words.
import { useId } from "react";

import { field } from "@/components/ui/styles";
import { WORDS_HINT } from "@/lib/board-words";

export interface TypedWords {
  titles: string;
  places: string;
}

export function WordFields({
  value,
  onChange,
}: {
  value: TypedWords;
  onChange: (value: TypedWords) => void;
}) {
  const hint = useId();
  return (
    <>
      <label className="block text-sm font-medium">
        Words in the job title
        <input
          className={field}
          placeholder="engineer, developer"
          aria-describedby={hint}
          value={value.titles}
          onChange={(event) => onChange({ ...value, titles: event.target.value })}
        />
      </label>
      <label className="block text-sm font-medium">
        Words in the location
        <input
          className={field}
          placeholder="remote, europe"
          aria-describedby={hint}
          value={value.places}
          onChange={(event) => onChange({ ...value, places: event.target.value })}
        />
      </label>
      <p id={hint} className="text-sm text-muted">
        {WORDS_HINT}
      </p>
    </>
  );
}
