import type { ReactNode } from "react";

import type { ApplicationStatus } from "@/lib/applications";

import { Icon, type IconName } from "./icon";

// Each tone is a light fill with a dark text of the same colour; all pass AA.
const TONES = {
  green: "bg-emerald-50 text-emerald-800",
  blue: "bg-sky-50 text-sky-800",
  violet: "bg-violet-50 text-violet-800",
  amber: "bg-amber-50 text-amber-800",
  rose: "bg-rose-50 text-rose-800",
  stone: "bg-sand text-stone-700",
} as const;

export type Tone = keyof typeof TONES;

/** A small rounded label: a fact about a job, a status, a warning. */
export function Pill({
  tone = "stone",
  icon,
  children,
}: {
  tone?: Tone;
  icon?: IconName;
  children: ReactNode;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium break-words ${TONES[tone]}`}
    >
      {icon && <Icon name={icon} className="size-3.5" />}
      {children}
    </span>
  );
}

/** The colour of each application status, used by cards and the board. */
export const STATUS_TONE: Record<ApplicationStatus, Tone> = {
  shortlisted: "stone",
  applied: "blue",
  replied: "violet",
  interview: "amber",
  offer: "green",
  rejected: "rose",
};
