"use client";

// "Did you apply to these?": the apply links opened earlier that got no answer, above the board.
// The list is this browser's own (`lib/apply-clicks.ts`); only a "Yes" is saved to the account.
import { useRef } from "react";

import { DidYouApply, mayNotHaveApplied } from "@/components/did-you-apply";
import { card } from "@/components/ui/styles";
import { type Application, type ApplicationDetail, STATUS_LABEL } from "@/lib/applications";
import { type ApplyClick, applyClicks, forgetApplyClicks } from "@/lib/apply-clicks";
import { dayFromToday, dayText } from "@/lib/follow-up";

export interface Unanswered {
  click: ApplyClick;
  applicationId: string | null; // set when the job is on the board
}

/** What is still worth asking. Jobs that moved past Shortlisted since are forgotten here. */
export function unansweredClicks(items: readonly Application[]): Unanswered[] {
  const found = applyClicks().map((click) => ({
    click,
    tracked: items.find((a) => a.id === click.id || a.job?.id === click.id),
  }));
  const answered = found.filter(({ tracked }) => !mayNotHaveApplied(tracked?.status));
  forgetApplyClicks(answered.map(({ click }) => click.id));
  return found
    .filter((entry) => !answered.includes(entry))
    .map(({ click, tracked }) => ({
      click,
      applicationId: tracked?.id ?? (click.kind === "application" ? click.id : null),
    }));
}

interface Props {
  clicks: readonly Unanswered[];
  onApplied: (announcement: string) => void;
  onNotYet: (announcement: string) => void;
}

export function UnansweredClicks({ clicks, onApplied, onNotYet }: Props) {
  const heading = useRef<HTMLHeadingElement>(null);
  if (clicks.length === 0) return null;
  return (
    <section aria-labelledby="unanswered-heading" className={`${card} mb-6 px-5 py-4`}>
      <h2
        id="unanswered-heading"
        ref={heading}
        tabIndex={-1} // takes the focus when the pressed button goes with its row
        className="text-lg font-semibold focus:outline-none"
      >
        Did you apply to these? ({clicks.length})
      </h2>
      <p className="mt-1 text-sm text-muted">
        You opened their apply links. This list is kept in this browser only, until you sign out.
      </p>
      <ul className="mt-3 space-y-3">
        {clicks.map(({ click, applicationId }) => (
          <li key={click.id}>
            <DidYouApply
              title={click.title}
              target={
                applicationId
                  ? { applicationId, jobId: click.kind === "job" ? click.id : null }
                  : { jobId: click.id }
              }
              openedOn={dayText(dayFromToday(0, new Date(click.at)))}
              onApplied={(detail: ApplicationDetail) => {
                heading.current?.focus();
                onApplied(`${click.title} is now in ${STATUS_LABEL[detail.status]}.`);
              }}
              onClose={() => {
                heading.current?.focus();
                onNotYet(`${click.title}: not applied yet.`);
              }}
            />
          </li>
        ))}
      </ul>
    </section>
  );
}
