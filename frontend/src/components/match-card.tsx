// One ranked job. Everything from the post is shown as plain text (React escapes it).
import { WhyThisScore } from "@/components/match-explanation";
import { TrackButton } from "@/components/track-button";
import { ApplyLinks } from "@/components/ui/apply-links";
import { CompanyAvatar } from "@/components/ui/company-avatar";
import { Icon } from "@/components/ui/icon";
import { Pill } from "@/components/ui/pill";
import { ScoreRing } from "@/components/ui/score-ring";
import { liftCard } from "@/components/ui/styles";
import { type Match, postedDate, REMOTE, salary, SENIORITY, warnings } from "@/lib/matches/format";

/** Skills the CV has get a tick and a green fill; missing ones say so in words, not by colour. */
function Skills({ stack, missing }: { stack: string[]; missing: string[] }) {
  if (stack.length === 0) return null;
  const lacking = new Set(missing);
  return (
    <ul aria-label="Skills the job lists" className="flex flex-wrap gap-1.5 text-sm">
      {stack.map((name, index) => (
        <li
          key={`${index}-${name}`}
          className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-0.5 break-all ${
            lacking.has(name)
              ? "bg-sand text-stone-700"
              : "bg-emerald-50 font-medium text-emerald-800"
          }`}
        >
          {!lacking.has(name) && <Icon name="check" className="size-3.5" />}
          {name}
          {lacking.has(name) && <span className="sr-only"> (missing)</span>}
        </li>
      ))}
    </ul>
  );
}

/** Remote policy, seniority and salary as coloured pills; nothing for what the post omits. */
function Facts({ job }: { job: Match["job"] }) {
  const pay = salary(job);
  if (!job.remote_policy && !job.seniority && !pay) return null;
  return (
    <p className="flex flex-wrap gap-1.5">
      {job.remote_policy && (
        <Pill
          tone={job.remote_policy === "remote" ? "green" : "blue"}
          icon={job.remote_policy === "remote" ? "globe" : "building"}
        >
          {REMOTE[job.remote_policy]}
        </Pill>
      )}
      {job.seniority && <Pill tone="violet">{SENIORITY[job.seniority]}</Pill>}
      {pay && <Pill tone="amber">{pay}</Pill>}
    </p>
  );
}

/** The featured card's side panel: what the list already knows, so it costs no request. */
function AtAGlance({ match }: { match: Match }) {
  const { stack } = match.job;
  const lacking = new Set(match.missing_skills);
  const have = stack.filter((name) => !lacking.has(name)).length;
  const share = stack.length > 0 ? (have / stack.length) * 100 : 0;
  return (
    <div className="rounded-2xl bg-linear-to-br from-orange-50 to-amber-50 p-5">
      <p className="font-semibold">At a glance</p>
      {stack.length > 0 ? (
        <>
          <p className="mt-3 flex justify-between text-sm text-muted">
            Your skills cover
            <b className="text-ink">
              {have} of {stack.length}
            </b>
          </p>
          <svg
            viewBox="0 0 100 6"
            preserveAspectRatio="none"
            aria-hidden="true"
            className="mt-1.5 h-2 w-full"
          >
            <rect width="100" height="6" rx="3" className="fill-orange-100" />
            <rect width={share} height="6" rx="3" className="fill-orange-500" />
          </svg>
        </>
      ) : (
        <p className="mt-3 text-sm text-muted">The post lists no technologies.</p>
      )}
      <p className="mt-4 flex items-center gap-2 text-sm">
        <Icon
          name={match.filters_failed ? "alert" : "check"}
          className={`size-4 ${match.filters_failed ? "text-amber-700" : "text-emerald-700"}`}
        />
        {match.filters_failed ? "Fails one of your filters" : "No filter of yours fails"}
      </p>
    </div>
  );
}

export function MatchCard({
  match,
  embeddingsEnabled,
  featured = false,
}: {
  match: Match;
  embeddingsEnabled: boolean;
  featured?: boolean; // the first card of the first page: wider, with a summary beside it
}) {
  const { job } = match;
  const title = job.title ?? "Untitled job";
  const posted = postedDate(job.posted_at);
  const notes = warnings(match, embeddingsEnabled);

  const body = (
    <div className="flex min-w-0 flex-col gap-4">
      {featured && (
        <p className="text-xs font-bold tracking-wider text-orange-800 uppercase">Top match</p>
      )}
      <div className="flex items-start gap-4">
        <CompanyAvatar name={job.company} size={featured ? "lg" : "md"} />
        <div className="min-w-0 flex-1">
          <h2
            className={`font-semibold tracking-tight break-words ${
              featured ? "text-xl" : "text-lg leading-snug"
            }`}
          >
            {title}
          </h2>
          <p className="text-sm break-words text-muted">{job.company ?? "Company not stated"}</p>
        </div>
        <ScoreRing score={match.score} />
      </div>
      <Facts job={job} />
      {notes.length > 0 && (
        <ul aria-label="Warnings" className="flex flex-wrap gap-1.5">
          {notes.map((note) => (
            <li key={note}>
              <Pill tone="amber" icon="alert">
                {note}
              </Pill>
            </li>
          ))}
        </ul>
      )}
      <Skills stack={job.stack} missing={match.missing_skills} />
    </div>
  );

  return (
    <article className={liftCard}>
      {featured ? (
        <div className="grid gap-6 lg:grid-cols-[1.4fr_1fr]">
          {body}
          <AtAGlance match={match} />
        </div>
      ) : (
        body
      )}
      {/* mt-auto keeps the actions at the bottom when cards in a row differ in height. */}
      <div className="mt-auto flex flex-wrap items-center gap-2 pt-5">
        {posted && <span className="text-xs text-muted">Posted {posted}</span>}
        <div className="ml-auto flex flex-wrap items-center justify-end gap-2">
          <TrackButton
            jobId={job.id}
            title={title}
            applicationId={match.application_id}
            status={match.application_status}
          />
          <ApplyLinks url={job.apply_url} email={job.apply_email} postUrl={job.post_url} />
        </div>
      </div>
      <WhyThisScore jobId={job.id} />
    </article>
  );
}
