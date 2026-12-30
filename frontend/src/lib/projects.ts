// The projects an email draft may quote: what the form holds, its checks and the request body.
import type { components } from "@/lib/api/schema";
import { looksWrong } from "@/lib/profile";

export type Project = components["schemas"]["ProjectRead"];
export type ProjectBody = components["schemas"]["ProjectWrite"];

// The API's own limits (`app/models/application_profile.py`, `app/cv/skills.py`).
export const MAX_PROJECTS = 10;
const MAX_NAME = 100;
const MAX_DESCRIPTION = 300;
const MAX_SKILLS = 20;
const MAX_SKILL = 50;
const MAX_LINK = 500;

/** One project as typed. `key` only tells the cards apart on screen; it is never sent. */
export interface ProjectForm {
  key: number;
  name: string;
  description: string;
  skills: string; // separated by commas
  url: string;
}
export type ProjectField = Exclude<keyof ProjectForm, "key">;

let lastKey = 0;
export const emptyProject = (): ProjectForm => ({
  key: ++lastKey,
  name: "",
  description: "",
  skills: "",
  url: "",
});

export const toProjectForms = (saved: Project[] | undefined): ProjectForm[] =>
  (saved ?? []).map(({ name, description, skills, url }) => ({
    ...emptyProject(),
    name,
    description,
    skills: skills.join(", "),
    url: url ?? "",
  }));

/** The id of one input, so a message can point at it. */
export const projectFieldId = (key: number, name: ProjectField) => `project-${key}-${name}`;

const oneLine = (text: string) => text.trim().replace(/\s+/g, " "); // as the API stores it

function skillNames(text: string): string[] {
  const names = text.split(",").map(oneLine).filter(Boolean);
  // The API drops repeated names too; doing it here keeps the count in the message right.
  return names.filter(
    (name, i) => names.findIndex((other) => other.toLowerCase() === name.toLowerCase()) === i,
  );
}

function toProject(form: ProjectForm): ProjectBody {
  return {
    name: oneLine(form.name),
    description: oneLine(form.description),
    skills: skillNames(form.skills),
    url: form.url.trim() || null,
  };
}

const isBlank = ({ name, description, skills, url }: ProjectBody) =>
  !name && !description && !skills?.length && !url;

/** What is wrong with one project and in which input, or null. */
function check(project: ProjectBody): [ProjectField, string] | null {
  const { name, description, skills = [], url } = project;
  if (!name) return ["name", "needs a name."];
  if (name.length > MAX_NAME) {
    return ["name", `has a name that is too long: at most ${MAX_NAME} characters.`];
  }
  if (!description) return ["description", "needs a description."];
  if (description.length > MAX_DESCRIPTION) {
    const most = `at most ${MAX_DESCRIPTION} characters, and it has ${description.length}.`;
    return ["description", `has a description that is too long: ${most}`];
  }
  if (skills.length > MAX_SKILLS) return ["skills", `can name at most ${MAX_SKILLS} skills.`];
  if (skills.some((skill) => skill.length > MAX_SKILL)) {
    return ["skills", `has a skill over ${MAX_SKILL} characters. Put commas between skills.`];
  }
  if (url && (url.length > MAX_LINK || looksWrong("url", url))) {
    return ["url", "has a link to check: it should look like https://example.com."];
  }
  return null;
}

/** The list to send (it replaces the saved one; untouched empty cards are left out), or the first
 * problem and the id of its input. */
export function toProjectsBody(
  forms: ProjectForm[],
): { projects: ProjectBody[] } | { problem: string; field: string } {
  const projects: ProjectBody[] = [];
  for (const [i, form] of forms.entries()) {
    const project = toProject(form);
    if (isBlank(project)) continue;
    const wrong = check(project);
    if (wrong) {
      return { problem: `Project ${i + 1} ${wrong[1]}`, field: projectFieldId(form.key, wrong[0]) };
    }
    projects.push(project);
  }
  return { projects };
}

/** Whether saving would change anything. An empty card that was only added does not count. */
export function sameProjects(forms: ProjectForm[], saved: Project[] | undefined): boolean {
  const filled = (list: ProjectForm[]) =>
    JSON.stringify(list.map(toProject).filter((project) => !isBlank(project)));
  return filled(forms) === filled(toProjectForms(saved));
}
