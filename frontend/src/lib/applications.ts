// The applications board and an application's page: how their values are worded.
import type { components } from "@/lib/api/schema";
import { safeMailLink } from "@/lib/matches/links";

export type Application = components["schemas"]["ApplicationOut"];
export type ApplicationDetail = components["schemas"]["ApplicationDetailOut"];
export type ApplicationPage = components["schemas"]["ApplicationPage"];
export type ApplicationEvent = components["schemas"]["ApplicationEventOut"];
export type ApplicationStatus = Application["status"];
/** What a card needs to know about a tracked job. */
export type Tracked = Pick<Application, "id" | "status">;
export type Draft = components["schemas"]["DraftOut"];

// The API's own limits (`app/models/application.py`).
export const MAX_NOTES_CHARS = 5_000;
export const MAX_DRAFT_CHARS = 10_000;

// One request carries the whole board: the API's largest page.
export const BOARD_LIMIT = 100;

/** The columns, left to right. A `Record` type, so a new status in the API fails the build. */
export const STATUS_LABEL: Record<ApplicationStatus, string> = {
  shortlisted: "Shortlisted",
  applied: "Applied",
  replied: "Replied",
  interview: "Interview",
  offer: "Offer",
  rejected: "Rejected",
};

export const STATUS_ORDER = Object.keys(STATUS_LABEL) as ApplicationStatus[];

/** The cards of each column, in the order the API sent them (most recently changed first). */
export function groupByStatus(
  items: readonly Application[],
): Record<ApplicationStatus, Application[]> {
  const columns: Record<ApplicationStatus, Application[]> = {
    shortlisted: [],
    applied: [],
    replied: [],
    interview: [],
    offer: [],
    rejected: [],
  };
  for (const item of items) columns[item.status].push(item);
  return columns;
}

/** Said above the board when it cannot hold everything, or null when it does. */
export function truncationNote(shown: number, total: number): string | null {
  return total > shown
    ? `Showing the ${shown} most recently changed of ${total} applications.`
    : null;
}

/** The draft as one text for the editor: the API stores a single text, so the subject leads it. */
export function draftText(draft: Pick<Draft, "subject" | "body">): string {
  return `Subject: ${draft.subject}\n\n${draft.body}`;
}

export const applicationAddress = (id: string): string => `/applications/${id}`;

/**
 * What to show about the post: the job while it exists, otherwise the copy the application kept.
 * `deleted` says the second case, or is null.
 */
export function postOf({ job, snapshot }: Pick<Application, "job" | "snapshot">) {
  const post = job ?? snapshot;
  const from = job ? null : snapshot.source_name;
  return {
    title: post.title ?? (from ? `Untitled post from ${from}` : "Untitled job"),
    company: post.company,
    applyUrl: post.apply_url,
    applyEmail: post.apply_email,
    postUrl: post.post_url,
    deleted: job ? null : from ? `Post deleted, from ${from}` : "Post deleted",
  };
}

/**
 * A link that opens the user's mail program with the text as it stands in the editor, or null when
 * the job has no address we would link to. A first line "Subject: ..." becomes the subject.
 */
export function mailtoLink(address: string | null, text: string): string | null {
  const link = safeMailLink(address); // one plain address: nothing that could add a header
  if (!link) return null;
  const found = /^Subject:[ \t]*([^\n]*)(?:\n+|$)/.exec(text);
  const body = found ? text.slice(found[0].length) : text;
  const parts = found ? [`subject=${encodeURIComponent(found[1]!.trim())}`] : [];
  parts.push(`body=${encodeURIComponent(body.replace(/\r?\n/g, "\r\n"))}`);
  return `${link.href}?${parts.join("&")}`;
}

/** The history of an application in words. */
export function describeEvent(event: ApplicationEvent): string {
  const to = STATUS_LABEL[event.to_status];
  return event.from_status === null
    ? `Started tracking as ${to}`
    : `Moved from ${STATUS_LABEL[event.from_status]} to ${to}`;
}

/** "1 Dec 2026, 09:30 UTC", or an empty text for a value that is not a date. */
export function eventTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  const text = date.toLocaleString("en-GB", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "UTC",
  });
  return `${text} UTC`;
}
