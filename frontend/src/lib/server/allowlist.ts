// Server-side only: which API calls the browser may make through us. Everything else is refused.
import type { ApiPath } from "@/lib/api/client";

// The auth endpoints can never be listed: their answers hold tokens, which must not reach the page.
type ForwardablePath = Exclude<ApiPath, `/api/v1/auth/${string}`>;

/** What a request body may be. Without this on a rule, no body is read or passed on. */
export interface BodyRule {
  types: readonly string[]; // allowed Content-Type values
  maxBytes: number;
  timeoutMs?: number;
  // Error codes whose message from the API is shown to the user. Only for codes whose message
  // the API picks from fixed phrases that never quote what was sent.
  apiMessages?: readonly string[];
}

export interface ForwardRule {
  method: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  path: ForwardablePath; // typed from openapi.json, so a rule for a missing endpoint fails to build
  query?: readonly string[]; // the query parameters passed on; any other one is dropped
  body?: BodyRule;
}

const JSON_BODY: BodyRule = { types: ["application/json"], maxBytes: 32 * 1024 };

// The API's own limit is CV_MAX_FILE_BYTES, 2 MB by default. Raising it there needs a change here.
const CV_BODY: BodyRule = {
  types: ["application/pdf", "text/plain", "application/octet-stream"],
  maxBytes: 2 * 1024 * 1024,
  timeoutMs: 30_000, // reading a PDF alone may take the API 10 s
  apiMessages: ["cv_too_large", "cv_unsupported_type", "cv_unreadable", "cv_busy"],
};

// An application may hold 5,000 characters of notes and a 10,000-character draft (the API's own
// limits). In JSON a character may take up to 6 bytes (a "é" escape), so 15,000 characters
// need at most 90,000 bytes. Raising the API's limits needs a change here.
const APPLICATION_BODY: BodyRule = { types: ["application/json"], maxBytes: 96 * 1024 };

// The details for job forms: about 5,000 characters, and 10 projects of up to 1,900 (a name, a
// description, 20 skills and a link). At 6 bytes each that is about 144,000 bytes, plus the names.
const PROFILE_BODY: BodyRule = { types: ["application/json"], maxBytes: 160 * 1024 };

// POST /sources and POST /applications can answer 409 `quota_exceeded`. Its message is shown as it
// is: the API builds it from a fixed phrase and two numbers ("You have reached the limit of 20
// sources. Delete one to add another."), never from anything the user sent. Any other 409 stays
// the plain "conflict" (a duplicate feed, a job already tracked).
const QUOTA_BODY: BodyRule = { ...JSON_BODY, apiMessages: ["quota_exceeded"] };

export const FORWARD_RULES: readonly ForwardRule[] = [
  { method: "GET", path: "/api/v1/users/me" },
  {
    method: "GET",
    path: "/api/v1/matches",
    query: ["limit", "offset", "min_score", "include_filtered", "source_id"],
  },
  { method: "GET", path: "/api/v1/matches/status" },
  { method: "GET", path: "/api/v1/matches/{job_id}" },
  { method: "POST", path: "/api/v1/matches/rescore" },
  { method: "GET", path: "/api/v1/cv" },
  { method: "PUT", path: "/api/v1/cv", body: CV_BODY },
  { method: "DELETE", path: "/api/v1/cv" },
  { method: "GET", path: "/api/v1/cv/skills" },
  { method: "PUT", path: "/api/v1/cv/skills", body: JSON_BODY },
  { method: "GET", path: "/api/v1/preferences" },
  { method: "PUT", path: "/api/v1/preferences", body: JSON_BODY },
  { method: "GET", path: "/api/v1/profile" },
  { method: "PUT", path: "/api/v1/profile", body: PROFILE_BODY },
  { method: "DELETE", path: "/api/v1/profile" },
  { method: "GET", path: "/api/v1/sources", query: ["limit", "offset"] },
  { method: "POST", path: "/api/v1/sources", body: QUOTA_BODY },
  { method: "GET", path: "/api/v1/sources/{source_id}" },
  { method: "PATCH", path: "/api/v1/sources/{source_id}", body: JSON_BODY },
  { method: "DELETE", path: "/api/v1/sources/{source_id}" },
  { method: "POST", path: "/api/v1/sources/{source_id}/sync" },
  { method: "GET", path: "/api/v1/jobs", query: ["limit", "offset", "source_id"] },
  { method: "POST", path: "/api/v1/jobs/{job_id}/extract" },
  {
    method: "GET",
    path: "/api/v1/applications",
    query: ["status", "due_by", "limit", "offset"],
  },
  { method: "POST", path: "/api/v1/applications", body: QUOTA_BODY },
  { method: "GET", path: "/api/v1/applications/{application_id}" },
  { method: "PATCH", path: "/api/v1/applications/{application_id}", body: APPLICATION_BODY },
  { method: "DELETE", path: "/api/v1/applications/{application_id}" },
  { method: "POST", path: "/api/v1/applications/{application_id}/draft" },
];

// Every path parameter of this API is a UUID.
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const PARAMETER = /^\{\w+\}$/; // such as {job_id}

function matches(pattern: string, path: string): boolean {
  const expected = pattern.split("/");
  const actual = path.split("/");
  return (
    expected.length === actual.length &&
    expected.every((part, i) =>
      PARAMETER.test(part) ? UUID.test(actual[i]!) : part === actual[i],
    )
  );
}

/** Only the listed names, each once. `URLSearchParams` encodes the values again. */
function allowedQuery(search: URLSearchParams, names: readonly string[]): string {
  const kept = new URLSearchParams();
  for (const name of names) {
    const value = search.get(name);
    if (value !== null) kept.set(name, value); // the API checks what the value says
  }
  const text = kept.toString();
  return text ? `?${text}` : "";
}

/**
 * The API call for these URL segments (what follows `/api/v1/`) and this query, or null if not
 * allowed.
 *
 * A fixed segment must be equal and a parameter must be a UUID, so "..", encoded slashes and
 * other tricks never match.
 */
export function forwardTarget(
  method: string,
  segments: readonly string[],
  search: URLSearchParams = new URLSearchParams(),
  rules: readonly ForwardRule[] = FORWARD_RULES,
): { path: string; body?: BodyRule } | null {
  // A "/" inside one segment would change how many parts the joined path has.
  if (segments.some((segment) => segment.includes("/"))) return null;
  const path = `/api/v1/${segments.join("/")}`;
  const rule = rules.find((r) => r.method === method && matches(r.path, path));
  if (!rule) return null;
  return { path: path + allowedQuery(search, rule.query ?? []), body: rule.body };
}
