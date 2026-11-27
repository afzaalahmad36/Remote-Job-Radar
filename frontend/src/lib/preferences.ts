// The preferences form: what the fields hold, and the request body made from them.
import type { components } from "@/lib/api/schema";

export type Preferences = components["schemas"]["PreferencesRead"];
export type PreferencesBody = components["schemas"]["PreferencesWrite"];
type Seniority = Preferences["seniority_levels"][number];
type RemotePolicy = Preferences["remote_policies"][number];
type Period = NonNullable<Preferences["salary_period"]>;

export const MAX_NOTES_CHARS = 2_000;
const MAX_SALARY = 1_000_000_000;

export const PERIODS: Record<Period, string> = {
  year: "per year",
  month: "per month",
  week: "per week",
  day: "per day",
  hour: "per hour",
};

export interface FormValues {
  seniority: Seniority[];
  remote: RemotePolicy[];
  salary: string; // as typed
  currency: string;
  period: Period | "";
  notes: string;
}

export function toForm(saved: Preferences): FormValues {
  return {
    seniority: saved.seniority_levels,
    remote: saved.remote_policies,
    salary: saved.min_salary === null ? "" : String(saved.min_salary),
    currency: saved.salary_currency ?? "",
    period: saved.salary_period ?? "",
    notes: saved.notes ?? "",
  };
}

/** The body to send (it replaces everything stored), or what is wrong with the form. */
export function toBody(values: FormValues): { body: PreferencesBody } | { problem: string } {
  const salary = values.salary.trim();
  const currency = values.currency.trim().toUpperCase();
  const given = [salary, currency, values.period].filter(Boolean).length;
  if (given !== 0 && given !== 3) {
    return { problem: "A minimum salary needs an amount, a currency and a period together." };
  }
  if (given === 3) {
    if (!/^\d+$/.test(salary) || Number(salary) < 1 || Number(salary) > MAX_SALARY) {
      return { problem: "The salary must be a whole number above zero, without separators." };
    }
    if (!/^[A-Z]{3}$/.test(currency)) {
      return { problem: "The currency must be a 3-letter code such as USD." };
    }
  }
  return {
    body: {
      seniority_levels: values.seniority,
      remote_policies: values.remote,
      min_salary: salary ? Number(salary) : null,
      salary_currency: currency || null,
      salary_period: values.period || null,
      notes: values.notes.trim() ? values.notes : null,
    },
  };
}
