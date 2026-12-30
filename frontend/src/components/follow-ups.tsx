"use client";

// "Time to follow up": the applications whose reminder has come, above the board. It asks the API,
// because the board holds only the 100 most recently changed. Nothing is sent to anyone.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { Pill, STATUS_TONE } from "@/components/ui/pill";
import { button, card } from "@/components/ui/styles";
import {
  type Application,
  applicationAddress,
  type ApplicationPage,
  BOARD_LIMIT,
  postOf,
  STATUS_LABEL,
} from "@/lib/applications";
import { callOurApi } from "@/lib/browser-api";
import { dayFromToday, dayText } from "@/lib/follow-up";
import { messageFor } from "@/lib/messages";

interface ItemProps {
  application: Application;
  onChanged: (announcement: string) => void;
}

function DueItem({ application, onChanged }: ItemProps) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const { title, company } = postOf(application);
  const day = application.follow_up_on!; // only applications with a date are listed

  async function remind(next: string | null) {
    setBusy(true);
    setProblem("");
    const result = await callOurApi<unknown>(`/api/v1/applications/${application.id}`, {
      method: "PATCH",
      body: JSON.stringify({ follow_up_on: next }),
      contentType: "application/json",
    });
    setBusy(false);
    if (result.kind === "signed_out") router.replace(result.signIn);
    else if (result.kind === "ok") {
      onChanged(
        next ? `${title}: reminder set for ${dayText(next)}.` : `${title}: reminder removed.`,
      );
    } else if (result.code === "not_found") onChanged(`${title} is no longer tracked.`);
    else setProblem(messageFor(result.code));
  }

  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-3 py-3">
      <div className="min-w-48 flex-1">
        <p className="font-semibold break-words">{title}</p>
        <p className="mt-1 flex flex-wrap items-center gap-2 text-sm text-muted">
          <Pill tone={STATUS_TONE[application.status]}>{STATUS_LABEL[application.status]}</Pill>
          <span className="break-words">
            {company && `${company} · `}
            {day === dayFromToday() ? "due today" : `due since ${dayText(day)}`}
          </span>
        </p>
      </div>
      <p className="flex flex-wrap gap-2">
        <button
          type="button"
          aria-label={`Remind me in a week: ${title}`}
          className={button.secondary}
          disabled={busy}
          onClick={() => remind(dayFromToday(7))}
        >
          Remind me in a week
        </button>
        <button
          type="button"
          aria-label={`Done: ${title}`}
          className={button.secondary}
          disabled={busy}
          onClick={() => remind(null)}
        >
          Done
        </button>
        <Link
          aria-label={`Open ${title}`}
          className={button.secondary}
          href={applicationAddress(application.id)}
        >
          Open
        </Link>
      </p>
      {problem && (
        <p role="alert" className="w-full text-sm text-rose-800">
          {problem}
        </p>
      )}
    </li>
  );
}

interface Props {
  version: number; // changes when the board is read again: a move may set or remove a reminder
  onChanged: (announcement: string) => void;
}

export function FollowUps({ version, onChanged }: Props) {
  const router = useRouter();
  const [due, setDue] = useState<ApplicationPage | null>(null);
  const [problem, setProblem] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    const query = `due_by=${dayFromToday()}&limit=${BOARD_LIMIT}`;
    callOurApi<ApplicationPage>(`/api/v1/applications?${query}`, { signal: controller.signal })
      .then((result) => {
        if (controller.signal.aborted) return;
        if (result.kind === "signed_out") return router.replace(result.signIn);
        setProblem(result.kind === "ok" ? "" : messageFor(result.code));
        if (result.kind === "ok") setDue(result.data);
      })
      .catch(() => undefined); // only an abort throws
    return () => controller.abort();
  }, [router, version]);

  if (problem) {
    return (
      <p role="alert" className="mb-5 text-sm text-rose-800">
        Your reminders could not be loaded. {problem}
      </p>
    );
  }
  if (!due || due.total === 0) return null;
  return (
    <section
      aria-labelledby="follow-ups-heading"
      className={`${card} mb-6 border-l-4 border-l-amber-400 px-5 pt-4 pb-2`}
    >
      <h2
        id="follow-ups-heading"
        ref={heading}
        tabIndex={-1} // takes the focus when the pressed button goes with its row
        className="text-lg font-semibold focus:outline-none"
      >
        Time to follow up ({due.total})
      </h2>
      <ul className="mt-1 divide-y divide-line">
        {due.items.map((application) => (
          <DueItem
            key={application.id}
            application={application}
            onChanged={(announcement) => {
              heading.current?.focus();
              onChanged(announcement);
            }}
          />
        ))}
      </ul>
    </section>
  );
}
