"use client";

// Preferences are personal data like the CV: kept only in this component's memory.
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";

import { callOurApi } from "@/lib/browser-api";
import { REMOTE, SENIORITY } from "@/lib/matches/format";
import { messageFor } from "@/lib/messages";
import {
  type FormValues,
  MAX_NOTES_CHARS,
  PERIODS,
  type Preferences,
  toBody,
  toForm,
} from "@/lib/preferences";

const FIELD = "mt-1 block rounded border border-slate-400 px-2 py-1";
const INVALID = "The preferences could not be saved. Check the values.";

function Choices<T extends string>({
  legend,
  labels,
  chosen,
  onChange,
}: {
  legend: string;
  labels: Record<T, string>;
  chosen: T[];
  onChange: (next: T[]) => void;
}) {
  return (
    <fieldset>
      <legend className="font-semibold">{legend}</legend>
      <p className="text-sm text-slate-700">None ticked means any.</p>
      <div className="mt-1 flex flex-wrap gap-4">
        {(Object.keys(labels) as T[]).map((value) => (
          <label key={value} className="flex items-center gap-1">
            <input
              type="checkbox"
              checked={chosen.includes(value)}
              onChange={(event) =>
                onChange(
                  event.target.checked
                    ? [...chosen, value]
                    : chosen.filter((other) => other !== value),
                )
              }
            />
            {labels[value]}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function Form({ initial }: { initial: Preferences }) {
  const router = useRouter();
  const [values, setValues] = useState<FormValues>(() => toForm(initial));
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [saved, setSaved] = useState(false);

  function change(changes: Partial<FormValues>) {
    setValues((now) => ({ ...now, ...changes }));
    setSaved(false);
    setProblem("");
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const made = toBody(values);
    if ("problem" in made) return setProblem(made.problem);
    setBusy(true);
    const result = await callOurApi<Preferences>("/api/v1/preferences", {
      method: "PUT",
      body: JSON.stringify(made.body),
      contentType: "application/json",
    });
    setBusy(false);
    if (result.kind === "signed_out") router.replace(result.signIn);
    else if (result.kind === "error") {
      setProblem(result.code === "invalid_input" ? INVALID : messageFor(result.code));
    } else {
      setValues(toForm(result.data)); // as stored: the notes may have been masked
      setSaved(true);
    }
  }

  return (
    <form method="post" onSubmit={submit} noValidate className="space-y-6">
      <Choices
        legend="Level"
        labels={SENIORITY}
        chosen={values.seniority}
        onChange={(seniority) => change({ seniority })}
      />
      <Choices
        legend="Work location"
        labels={REMOTE}
        chosen={values.remote}
        onChange={(remote) => change({ remote })}
      />
      <fieldset>
        <legend className="font-semibold">Minimum salary</legend>
        <p className="text-sm text-slate-700">
          Fill in all three or none. Currencies are never converted.
        </p>
        <div className="mt-1 flex flex-wrap gap-3">
          <label className="block text-sm">
            Amount
            <input
              inputMode="numeric"
              className={`${FIELD} w-32`}
              value={values.salary}
              onChange={(event) => change({ salary: event.target.value })}
            />
          </label>
          <label className="block text-sm">
            Currency
            <input
              maxLength={3}
              placeholder="USD"
              className={`${FIELD} w-20 uppercase`}
              value={values.currency}
              onChange={(event) => change({ currency: event.target.value })}
            />
          </label>
          <label className="block text-sm">
            Period
            <select
              className={FIELD}
              value={values.period}
              onChange={(event) => change({ period: event.target.value as FormValues["period"] })}
            >
              <option value="">Not set</option>
              {Object.entries(PERIODS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
        </div>
      </fieldset>
      <div>
        <label className="block font-semibold" htmlFor="notes">
          Notes
        </label>
        <p id="notes-help" className="text-sm text-slate-700">
          For you only: they do not affect scores. Email addresses, phone numbers and links are
          hidden before saving.
        </p>
        <textarea
          id="notes"
          aria-describedby="notes-help"
          rows={4}
          maxLength={MAX_NOTES_CHARS}
          className={`${FIELD} w-full`}
          value={values.notes}
          onChange={(event) => change({ notes: event.target.value })}
        />
        <p className="text-sm text-slate-600">
          {values.notes.length} of {MAX_NOTES_CHARS.toLocaleString("en-US")} characters
        </p>
      </div>
      {problem && (
        <p role="alert" className="text-red-700">
          {problem}
        </p>
      )}
      {saved && <p role="status">Preferences saved. Your jobs are being scored again.</p>}
      <button
        type="submit"
        disabled={busy}
        className="rounded bg-slate-900 px-3 py-1.5 text-white disabled:opacity-60"
      >
        Save preferences
      </button>
    </form>
  );
}

export function PreferencesForm() {
  const router = useRouter();
  const [state, setState] = useState<{ saved: Preferences } | { problem: string } | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    callOurApi<Preferences>("/api/v1/preferences", { signal: controller.signal })
      .then((result) => {
        if (controller.signal.aborted) return;
        if (result.kind === "signed_out") router.replace(result.signIn);
        else if (result.kind === "ok") setState({ saved: result.data });
        else setState({ problem: messageFor(result.code) });
      })
      .catch(() => undefined); // only an abort throws
    return () => controller.abort();
  }, [router, attempt]);

  if (!state) return <p role="status">Loading…</p>;
  // No form without the stored values: saving an empty one would erase them.
  if ("problem" in state) {
    return (
      <>
        <p role="alert">{state.problem}</p>
        <button
          type="button"
          className="mt-3 underline"
          onClick={() => {
            setState(null);
            setAttempt((n) => n + 1);
          }}
        >
          Try again
        </button>
      </>
    );
  }
  return <Form initial={state.saved} />;
}
