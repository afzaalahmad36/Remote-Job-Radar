// Helpers for the sources page.
import type { components } from "@/lib/api/schema";

export type Source = components["schemas"]["SourceRead"];

export const MAX_NAME_CHARS = 255;
export const MAX_URL_CHARS = 2048; // the API's limit

// The API refuses unsafe addresses (such as private network ones). Its words are not shown.
export const BAD_ADDRESS =
  "The address could not be used. It must be a public http or https feed address.";

export const BAD_BOARD_ADDRESS =
  "The address could not be used. It must be a company's jobs page on Greenhouse, Lever or Ashby, for example https://jobs.lever.co/company.";

/** What is obviously wrong with an address, before asking the API. */
export function addressProblem(value: string): string | null {
  const url = URL.canParse(value) ? new URL(value) : null;
  return url && ["http:", "https:"].includes(url.protocol) ? null : BAD_ADDRESS;
}

/** A feed's address, or a company's jobs page. */
export function feedAddress(source: Source): string {
  const url = source.config.url;
  return typeof url === "string" ? url : "";
}

/** "1 Dec 2026, 09:30 UTC", or "never". */
// What the API writes in `last_error` when a sync stored fewer posts than the feed had, because the
// user's limit of stored posts is reached (app/services/ingestion_service.py, JOB_LIMIT_NOTICE; a
// test keeps the two equal). The sync itself worked: it must not be shown as a failure.
export const JOB_LIMIT_PREFIX = "Job limit reached";

/** True when `last_error` is that notice and not a failure of the feed. */
export function leftPostsOut(source: Pick<Source, "last_error">): boolean {
  return source.last_error?.startsWith(JOB_LIMIT_PREFIX) ?? false;
}

export function syncTime(value: string | null): string {
  const date = value ? new Date(value) : null;
  if (!date || Number.isNaN(date.getTime())) return "never";
  const text = date.toLocaleString("en-GB", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "UTC",
  });
  return `${text} UTC`;
}
