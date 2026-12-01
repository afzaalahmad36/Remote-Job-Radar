// Helpers for the sources page.
import type { components } from "@/lib/api/schema";

export type Source = components["schemas"]["SourceRead"];

export const MAX_NAME_CHARS = 255;
export const MAX_URL_CHARS = 2048; // the API's limit

// The API refuses unsafe addresses (such as private network ones). Its words are not shown.
export const BAD_ADDRESS =
  "The address could not be used. It must be a public http or https feed address.";

/** What is obviously wrong with an address, before asking the API. */
export function addressProblem(value: string): string | null {
  const url = URL.canParse(value) ? new URL(value) : null;
  return url && ["http:", "https:"].includes(url.protocol) ? null : BAD_ADDRESS;
}

export function feedAddress(source: Source): string {
  const url = source.config.url;
  return typeof url === "string" ? url : "";
}

/** "1 Dec 2026, 09:30 UTC", or "never". */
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
