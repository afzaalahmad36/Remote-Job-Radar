"use client";

// The projects part of "My details". It only edits the list; the form around it saves everything.
import { useState } from "react";

import { Icon } from "@/components/ui/icon";
import { button, card, field } from "@/components/ui/styles";
import {
  emptyProject,
  MAX_PROJECTS,
  type ProjectField,
  projectFieldId,
  type ProjectForm,
} from "@/lib/projects";

const ADD_ID = "add-project";
const INPUTS: { name: ProjectField; label: string; hint?: string; placeholder?: string }[] = [
  { name: "name", label: "Name" },
  { name: "description", label: "Description", hint: "One or two sentences: a draft quotes them." },
  {
    name: "skills",
    label: "Skills",
    hint: "Separated by commas. They decide which jobs this project fits.",
    placeholder: "Python, React, PostgreSQL",
  },
  { name: "url", label: "Link (optional)", placeholder: "github.com/you/project" },
];

interface CardProps {
  project: ProjectForm;
  number: number;
  isNew: boolean;
  invalid?: string; // the id of the input a message is about
  onChange: (project: ProjectForm) => void;
  onMoveUp: () => void;
  onRemove: () => void;
}

function ProjectCard(props: CardProps) {
  const { project, number, isNew, invalid, onChange, onMoveUp, onRemove } = props;
  return (
    <li>
      <fieldset className="rounded-xl border border-line p-4">
        <legend className="px-1 text-sm font-semibold">Project {number}</legend>
        <div className="space-y-4">
          {INPUTS.map(({ name, label, hint, placeholder }) => {
            const id = projectFieldId(project.key, name);
            const wrong = invalid === id;
            const describedBy = [hint && `${id}-hint`, wrong && "profile-problem"].filter(Boolean);
            const shared = {
              id,
              value: project[name],
              placeholder,
              className: field,
              "aria-invalid": wrong || undefined,
              "aria-describedby": describedBy.join(" ") || undefined,
            };
            return (
              <div key={name}>
                <label htmlFor={id} className="text-sm font-medium">
                  {label}
                </label>
                {name === "description" ? (
                  <textarea
                    {...shared}
                    rows={3}
                    onChange={(event) => onChange({ ...project, [name]: event.target.value })}
                  />
                ) : (
                  <input
                    {...shared}
                    type="text"
                    inputMode={name === "url" ? "url" : undefined}
                    autoComplete="off"
                    autoFocus={isNew && name === "name"} // the user just asked for this card
                    onChange={(event) => onChange({ ...project, [name]: event.target.value })}
                  />
                )}
                {hint && (
                  <p id={`${id}-hint`} className="mt-1 text-sm text-muted">
                    {hint}
                  </p>
                )}
              </div>
            );
          })}
        </div>
        <p className="mt-3 flex flex-wrap gap-2">
          {number > 1 && (
            <button
              type="button"
              aria-label={`Move project ${number} up`}
              className={button.quiet}
              onClick={onMoveUp}
            >
              Move up
            </button>
          )}
          <button
            type="button"
            aria-label={`Remove project ${number}`}
            className={button.quiet}
            onClick={onRemove}
          >
            Remove
          </button>
        </p>
      </fieldset>
    </li>
  );
}

interface Props {
  projects: ProjectForm[];
  invalid?: string;
  onChange: (projects: ProjectForm[]) => void;
}

export function ProjectsEditor({ projects, invalid, onChange }: Props) {
  const [added, setAdded] = useState<number | null>(null);

  function add() {
    const project = emptyProject();
    setAdded(project.key);
    onChange([...projects, project]);
  }

  function moveUp(index: number) {
    const next = [...projects];
    next.splice(index - 1, 0, ...next.splice(index, 1));
    onChange(next);
  }

  return (
    <section aria-labelledby="projects-heading" className={`${card} p-6`}>
      <h2 id="projects-heading" className="text-lg font-semibold">
        Projects
      </h2>
      <p className="mt-1 text-sm text-muted">
        An email draft names up to two: the ones that share most skills with the job. When a post
        lists no skills, it names the first.
      </p>
      {projects.length > 0 && (
        <ol aria-label="Your projects" className="mt-4 space-y-4">
          {projects.map((project, i) => (
            <ProjectCard
              key={project.key}
              project={project}
              number={i + 1}
              isNew={project.key === added}
              invalid={invalid}
              onChange={(next) => onChange(projects.map((p) => (p.key === next.key ? next : p)))}
              onMoveUp={() => moveUp(i)}
              onRemove={() => {
                onChange(projects.filter((p) => p.key !== project.key));
                document.getElementById(ADD_ID)?.focus(); // the pressed button is gone
              }}
            />
          ))}
        </ol>
      )}
      <p className="mt-4 flex flex-wrap items-center gap-3">
        <button
          id={ADD_ID}
          type="button"
          // Not `disabled`: focus moves here after a removal, before the list is short again.
          aria-disabled={projects.length >= MAX_PROJECTS}
          className={`${button.secondary} aria-disabled:cursor-not-allowed aria-disabled:opacity-60`}
          onClick={() => projects.length < MAX_PROJECTS && add()}
        >
          <Icon name="plus" />
          Add a project
        </button>
        {projects.length >= MAX_PROJECTS && (
          <span className="text-sm text-muted">{MAX_PROJECTS} is the most you can save.</span>
        )}
      </p>
    </section>
  );
}
