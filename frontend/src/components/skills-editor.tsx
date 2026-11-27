"use client";

// The skills your jobs are compared with. Edits stay on screen until "Save skills".
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";

import type { components } from "@/lib/api/schema";
import { callOurApi } from "@/lib/browser-api";
import { SENIORITY } from "@/lib/matches/format";
import { messageFor } from "@/lib/messages";

export type SkillsView = components["schemas"]["CvSkillsRead"];

// The API's limits.
export const MAX_SKILLS = 100;
export const MAX_SKILL_CHARS = 50;

const INVALID = `The list could not be saved. Use at most ${MAX_SKILLS} skills of ${MAX_SKILL_CHARS} characters.`;

function Suggestions({ suggestions }: { suggestions: SkillsView["suggestions"] }) {
  const { years_of_experience: years, seniority } = suggestions;
  if (!years && !seniority) return null;
  return (
    <div className="mt-3 text-sm text-slate-700">
      <p>Guesses from your CV. They are only shown to you and never affect a score.</p>
      <ul className="list-disc pl-5">
        {years && <li>Years of experience: {years.value}</li>}
        {seniority && <li>Level: {SENIORITY[seniority.value]}</li>}
      </ul>
    </div>
  );
}

function Editor({ initial }: { initial: SkillsView }) {
  const router = useRouter();
  const [view, setView] = useState(initial); // as the API last told us
  const [skills, setSkills] = useState(initial.skills); // as on screen
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [saved, setSaved] = useState(false);
  const changed = JSON.stringify(skills) !== JSON.stringify(view.skills);

  function edit(next: string[]) {
    setSkills(next);
    setSaved(false);
    setProblem("");
  }

  function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const name = typed.trim().replace(/\s+/g, " ");
    if (!name) return;
    if (skills.some((skill) => skill.toLowerCase() === name.toLowerCase())) return setTyped("");
    if (skills.length >= MAX_SKILLS) return setProblem(INVALID);
    edit([...skills, name]);
    setTyped("");
  }

  async function save() {
    setBusy(true);
    setProblem("");
    const result = await callOurApi<SkillsView>("/api/v1/cv/skills", {
      method: "PUT",
      body: JSON.stringify({ skills }),
      contentType: "application/json",
    });
    setBusy(false);
    if (result.kind === "signed_out") router.replace(result.signIn);
    else if (result.kind === "error") {
      setProblem(result.code === "invalid_input" ? INVALID : messageFor(result.code));
    } else {
      setView(result.data);
      setSkills(result.data.skills); // the API may spell a name its own way
      setSaved(true);
    }
  }

  return (
    <>
      <p className="text-sm text-slate-700">
        {view.edited ? "Your own list." : "Found in your CV."} Add what is missing and remove what is
        wrong.
      </p>
      {skills.length === 0 ? (
        <p className="mt-3">No skills in the list.</p>
      ) : (
        <ul aria-label="Your skills" className="mt-3 flex flex-wrap gap-2 text-sm">
          {skills.map((skill) => (
            <li key={skill} className="flex items-center gap-1 rounded border px-2 py-0.5">
              <span className="break-all">{skill}</span>
              <button
                type="button"
                aria-label={`Remove ${skill}`}
                className="px-1"
                onClick={() => edit(skills.filter((other) => other !== skill))}
              >
                ×
              </button>
            </li>
          ))}
        </ul>
      )}
      <form method="post" onSubmit={add} className="mt-3 flex flex-wrap items-end gap-2">
        <label className="block text-sm">
          Add a skill
          <input
            value={typed}
            maxLength={MAX_SKILL_CHARS}
            onChange={(event) => setTyped(event.target.value)}
            className="mt-1 block rounded border border-slate-400 px-2 py-1"
          />
        </label>
        <button type="submit" className="rounded border border-slate-400 px-3 py-1 text-sm">
          Add
        </button>
      </form>
      <button
        type="button"
        disabled={busy || !changed}
        onClick={save}
        className="mt-3 rounded bg-slate-900 px-3 py-1.5 text-white disabled:opacity-60"
      >
        Save skills
      </button>
      {changed && <p className="mt-2 text-sm">You have changes that are not saved.</p>}
      {saved && (
        <p role="status" className="mt-2">
          Skills saved. Your jobs are being scored again.
        </p>
      )}
      {problem && (
        <p role="alert" className="mt-2 text-red-700">
          {problem}
        </p>
      )}
      <Suggestions suggestions={view.suggestions} />
    </>
  );
}

/** Give it a `key` that changes when a new CV is stored: the list is then read again. */
export function SkillsEditor() {
  const router = useRouter();
  const [state, setState] = useState<{ view: SkillsView } | { problem: string } | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    callOurApi<SkillsView>("/api/v1/cv/skills", { signal: controller.signal })
      .then((result) => {
        if (controller.signal.aborted) return;
        if (result.kind === "signed_out") router.replace(result.signIn);
        else if (result.kind === "ok") setState({ view: result.data });
        else setState({ problem: messageFor(result.code) });
      })
      .catch(() => undefined); // only an abort throws
    return () => controller.abort();
  }, [router]);

  return (
    <section aria-labelledby="skills">
      <h2 id="skills" className="text-lg font-semibold">
        Skills
      </h2>
      {!state && <p role="status">Loading skills…</p>}
      {state && "problem" in state && <p role="alert">{state.problem}</p>}
      {state && "view" in state && <Editor initial={state.view} />}
    </section>
  );
}
