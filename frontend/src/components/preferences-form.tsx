"use client";

// Preferences are personal data like the CV: kept only in this component's memory.
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";

import { LoadProblem } from "@/components/ui/states";
import { button, card, field } from "@/components/ui/styles";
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
    <fieldset className={`${card} p-6`}>
      <legend className="sr-only">{legend}</legend>
      {/* The legend stays for screen readers; this is the same words, laid out as a heading. */}
      <p aria-hidden="true" className="text-lg font-semibold">
        {legend}
      </p>
      <p className="text-sm text-muted">None ticked means any.</p>
      <div className="mt-4 flex flex-wrap gap-2">
        {(Object.keys(labels) as T[]).map((value) => (
          <label
            key={value}
            className="flex min-h-9 cursor-pointer items-center gap-2 rounded-full border border-line bg-white px-3.5 text-sm font-medium transition-colors hover:bg-sand has-[:checked]:border-orange-300 has-[:checked]:bg-orange-50 has-[:checked]:text-orange-900"
          >
            <input
              type="checkbox"
              className="size-4 accent-orange-700"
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
    <form method="post" onSubmit={submit} noValidate className="space-y-5">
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
      <fieldset className={`${card} p-6`}>
        <legend className="sr-only">Minimum salary</legend>
        <p aria-hidden="true" className="text-lg font-semibold">
          Minimum salary
        </p>
        <p className="text-sm text-muted">Fill in all three or none. Currencies are never converted.</p>
        <div className="mt-4 flex flex-wrap gap-3">
          <label className="block text-sm font-medium">
            Amount
            <input
              inputMode="numeric"
              className={`${field} w-36`}
              value={values.salary}
              onChange={(event) => change({ salary: event.target.value })}
            />
          </label>
          <label className="block text-sm font-medium">
            Currency
            <input
              maxLength={3}
              placeholder="USD"
              className={`${field} w-24 uppercase`}
              value={values.currency}
              onChange={(event) => change({ currency: event.target.value })}
            />
          </label>
          <label className="block text-sm font-medium">
            Period
            <select
              className={`${field} w-40`}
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
      <div className={`${card} p-6`}>
        <label className="block text-lg font-semibold" htmlFor="notes">
          Notes
        </label>
        <p id="notes-help" className="text-sm text-muted">
          For you only: they do not affect scores. Email addresses, phone numbers and links are
          hidden before saving.
        </p>
        <textarea
          id="notes"
          aria-describedby="notes-help"
          rows={4}
          maxLength={MAX_NOTES_CHARS}
          className={`${field} mt-3`}
          value={values.notes}
          onChange={(event) => change({ notes: event.target.value })}
        />
        <p className="mt-1 text-sm text-muted">
          {values.notes.length} of {MAX_NOTES_CHARS.toLocaleString("en-US")} characters
        </p>
      </div>
      {problem && (
        <p role="alert" className="rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {problem}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" disabled={busy} className={button.primary}>
          Save preferences
        </button>
        {saved && (
          <p role="status" className="text-sm text-emerald-800">
            Preferences saved. Your jobs are being scored again.
          </p>
        )}
      </div>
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

  if (!state) return <p role="status" className="text-muted">Loading…</p>;
  // No form without the stored values: saving an empty one would erase them.
  if ("problem" in state) {
    return (
      <LoadProblem
        problem={state.problem}
        onRetry={() => {
          setState(null);
          setAttempt((n) => n + 1);
        }}
      />
    );
  }
  return <Form initial={state.saved} />;
}
