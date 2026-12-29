// The user's details for job forms: the fields, in the order shown, and the request body.
import type { components } from "@/lib/api/schema";

export type Profile = components["schemas"]["ProfileRead"];
export type ProfileBody = components["schemas"]["ProfileWrite"];
// `projects` is a list, not a text field. This form does not send it, so saved ones stay.
export type FieldName = Exclude<keyof ProfileBody, "projects">;
export type FormValues = Record<FieldName, string>; // as typed

export interface FieldInfo {
  label: string;
  max: number; // the API's own limit (`app/models/application_profile.py`)
  type?: "email" | "tel" | "url"; // the keyboard a phone shows, and how it is checked
  autoComplete?: string;
  placeholder?: string;
  long?: boolean;
}

// A `Record` over the API's fields, so a new one there fails the build until it is placed here.
export const FIELDS: Record<FieldName, FieldInfo> = {
  full_name: { label: "Full name", max: 200, autoComplete: "name" },
  email: { label: "Email", max: 320, type: "email", autoComplete: "email" },
  phone: { label: "Phone", max: 50, type: "tel", autoComplete: "tel" },
  location: { label: "Location", max: 200, placeholder: "City, country" },
  linkedin_url: { label: "LinkedIn", max: 500, type: "url", placeholder: "linkedin.com/in/you" },
  github_url: { label: "GitHub", max: 500, type: "url", placeholder: "github.com/you" },
  portfolio_url: { label: "Portfolio", max: 500, type: "url", placeholder: "example.com" },
  introduction: { label: "Short introduction", max: 2_000, long: true },
  notice_period: { label: "Notice period", max: 200, placeholder: "One month" },
  salary_expectation: { label: "Salary expectation", max: 200 },
  work_permit: { label: "Work permit", max: 200 },
};

export const GROUPS: { title: string; names: FieldName[] }[] = [
  { title: "Contact", names: ["full_name", "email", "phone", "location"] },
  { title: "Links", names: ["linkedin_url", "github_url", "portfolio_url"] },
  {
    title: "Common answers",
    names: ["introduction", "notice_period", "salary_expectation", "work_permit"],
  },
];

const NAMES = Object.keys(FIELDS) as FieldName[];

export function toForm(saved: Profile): FormValues {
  return Object.fromEntries(NAMES.map((name) => [name, saved[name] ?? ""])) as FormValues;
}

/** What is saved, in the order shown, without the empty fields. */
export function savedFields(saved: Profile): { name: FieldName; label: string; value: string }[] {
  return GROUPS.flatMap(({ names }) => names).flatMap((name) => {
    const value = saved[name];
    return value ? [{ name, label: FIELDS[name].label, value }] : [];
  });
}

/** A rough check, so the message can name the field; the API's own check is the one that counts. */
function looksWrong(type: FieldInfo["type"], value: string): boolean {
  if (type === "email") return !/^[^\s@,;]+@[^\s@,;]+\.[^\s@,;]+$/.test(value);
  if (type !== "url") return false;
  const address = value.includes("://") ? value : `https://${value}`;
  if (/\s/.test(address) || !URL.canParse(address)) return true;
  const url = new URL(address);
  const web = url.protocol === "http:" || url.protocol === "https:";
  return !web || !url.hostname.includes(".") || Boolean(url.username || url.password);
}

/** The body to send (it replaces everything stored), or what is wrong and in which field. */
export function toBody(
  values: FormValues,
): { body: ProfileBody } | { problem: string; field: FieldName } {
  for (const name of NAMES) {
    const { label, max, type } = FIELDS[name];
    const value = values[name].trim();
    if (value.length > max) {
      return { problem: `${label} is too long: at most ${max} characters.`, field: name };
    }
    if (value && looksWrong(type, value)) {
      const example = type === "email" ? "name@example.com" : "https://example.com";
      return { problem: `Check ${label}: it should look like ${example}.`, field: name };
    }
  }
  return {
    body: Object.fromEntries(NAMES.map((name) => [name, values[name].trim() || null])),
  };
}
