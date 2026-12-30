"use client";

// The user's details for job forms: personal data stored as written, kept only in this component's
// memory. Each field can be copied from here.
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";

import { ProjectsEditor } from "@/components/projects-editor";
import { CopyButton } from "@/components/ui/copy-button";
import { LoadProblem } from "@/components/ui/states";
import { button, card, field } from "@/components/ui/styles";
import { callOurApi } from "@/lib/browser-api";
import { messageFor } from "@/lib/messages";
import {
  type FieldName,
  FIELDS,
  type FormValues,
  GROUPS,
  type Profile,
  toBody,
  toForm,
} from "@/lib/profile";
import { sameProjects, toProjectForms, toProjectsBody } from "@/lib/projects";
import { useLeaveWarning } from "@/lib/unsaved";

const INVALID = "Your details could not be saved. Check the email, the links and the projects.";
const API = "/api/v1/profile";

interface FieldProps {
  name: FieldName;
  value: string;
  invalid: boolean;
  onChange: (value: string) => void;
}

function Field({ name, value, invalid, onChange }: FieldProps) {
  const { label, type, long, autoComplete, placeholder } = FIELDS[name];
  const shared = {
    id: name,
    value,
    placeholder,
    className: field,
    "aria-invalid": invalid || undefined,
    "aria-describedby": invalid ? "profile-problem" : undefined,
  };
  return (
    <div>
      <label htmlFor={name} className="text-sm font-medium">
        {label}
      </label>
      <div className={`flex flex-wrap gap-x-3 gap-y-2 ${long ? "items-start" : "items-center"}`}>
        <div className="min-w-48 flex-1">
          {long ? (
            <textarea {...shared} rows={6} onChange={(event) => onChange(event.target.value)} />
          ) : (
            <input
              {...shared}
              // Not type="url": a browser would refuse "linkedin.com/in/you", which we accept.
              type="text"
              inputMode={type}
              autoComplete={autoComplete ?? "off"}
              onChange={(event) => onChange(event.target.value)}
            />
          )}
        </div>
        <CopyButton label={label} value={value} />
      </div>
    </div>
  );
}

/** "Delete my details", with a second click. */
function DeleteDetails({ onDeleted }: { onDeleted: () => void }) {
  const router = useRouter();
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  async function remove() {
    setBusy(true);
    setProblem("");
    const result = await callOurApi<void>(API, { method: "DELETE" });
    setBusy(false);
    if (result.kind === "signed_out") router.replace(result.signIn);
    else if (result.kind === "ok") onDeleted();
    else setProblem(messageFor(result.code));
  }

  if (!confirming) {
    return (
      <button
        type="button"
        className={`${button.quiet} text-rose-700 hover:bg-rose-50 hover:text-rose-800`}
        onClick={() => setConfirming(true)}
      >
        Delete my details
      </button>
    );
  }
  return (
    <div role="alert" className="w-full rounded-xl bg-amber-50 px-4 py-3 text-amber-950">
      <p>Delete everything on this page? Your CV and applications stay.</p>
      <p className="mt-3 flex flex-wrap gap-2">
        <button type="button" className={button.danger} disabled={busy} onClick={remove}>
          Yes, delete them
        </button>
        <button type="button" className={button.secondary} onClick={() => setConfirming(false)}>
          Keep them
        </button>
      </p>
      {problem && <p className="mt-2 text-sm text-rose-800">{problem}</p>}
    </div>
  );
}

function Form({ initial }: { initial: Profile }) {
  const router = useRouter();
  const [stored, setStored] = useState(initial);
  const [values, setValues] = useState<FormValues>(() => toForm(initial));
  const [projects, setProjects] = useState(() => toProjectForms(initial.projects));
  const [busy, setBusy] = useState(false);
  // `field` is the id of the input the problem is about.
  const [problem, setProblem] = useState<{ text: string; field?: string } | null>(null);
  const [message, setMessage] = useState("");
  const before = toForm(stored);
  const changed =
    (Object.keys(values) as FieldName[]).some((name) => values[name] !== before[name]) ||
    !sameProjects(projects, stored.projects);
  useLeaveWarning(changed);

  function show(next: Profile, text: string) {
    setStored(next);
    setValues(toForm(next)); // as stored: a link may have gained its "https://"
    setProjects(toProjectForms(next.projects));
    setProblem(null);
    setMessage(text);
  }

  function edited() {
    setProblem(null);
    setMessage("");
  }

  function refuse({ problem: text, field: id }: { problem: string; field: string }) {
    setProblem({ text, field: id });
    document.getElementById(id)?.focus();
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const made = toBody(values);
    if ("problem" in made) return refuse(made);
    const list = toProjectsBody(projects);
    if ("problem" in list) return refuse(list);
    setBusy(true);
    setProblem(null);
    const result = await callOurApi<Profile>(API, {
      method: "PUT",
      body: JSON.stringify({ ...made.body, projects: list.projects }),
      contentType: "application/json",
    });
    setBusy(false);
    if (result.kind === "signed_out") router.replace(result.signIn);
    else if (result.kind === "ok") show(result.data, "Saved your details.");
    else {
      setProblem({ text: result.code === "invalid_input" ? INVALID : messageFor(result.code) });
    }
  }

  return (
    <form method="post" onSubmit={submit} noValidate className="space-y-5">
      {GROUPS.map(({ title, names }) => (
        <fieldset key={title} className={`${card} p-6`}>
          <legend className="sr-only">{title}</legend>
          <p aria-hidden="true" className="text-lg font-semibold">
            {title}
          </p>
          <div className="mt-4 space-y-4">
            {names.map((name) => (
              <Field
                key={name}
                name={name}
                value={values[name]}
                invalid={problem?.field === name}
                onChange={(value) => {
                  setValues((now) => ({ ...now, [name]: value }));
                  edited();
                }}
              />
            ))}
          </div>
        </fieldset>
      ))}
      <ProjectsEditor
        projects={projects}
        invalid={problem?.field}
        onChange={(next) => {
          setProjects(next);
          edited();
        }}
      />
      {problem && (
        <p
          id="profile-problem"
          role="alert"
          className="rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-800"
        >
          {problem.text}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" disabled={busy || !changed} className={button.primary}>
          Save details
        </button>
        <span role="status" className="text-sm text-muted">
          {changed ? "Not saved yet." : message}
        </span>
        {stored.updated_at && (
          <DeleteDetails onDeleted={() => show({} as Profile, "Your details were deleted.")} />
        )}
      </div>
    </form>
  );
}

export function ProfileForm() {
  const router = useRouter();
  const [state, setState] = useState<{ saved: Profile } | { problem: string } | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    callOurApi<Profile>(API, { signal: controller.signal })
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
