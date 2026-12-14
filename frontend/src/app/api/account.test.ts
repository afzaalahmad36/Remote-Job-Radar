// @vitest-environment node
// `/api/account` and `/api/account/password`, called directly, with a fake FastAPI behind `fetch`.
import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { DELETE as deleteAccount } from "./account/route";
import { POST as changePassword } from "./account/password/route";

const ORIGIN = "http://127.0.0.1:3000";
const fetchMock = vi.fn<typeof fetch>();
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
const noContent = () => new Response(null, { status: 204 });

const TOKENS = { access_token: "access-2", refresh_token: "refresh-2", expires_in: 1800 };
const SESSION = "rjr_access=access-1; rjr_refresh=refresh-1";
const REFRESH_ONLY = "rjr_refresh=refresh-1";

const CASES = [
  {
    name: "change password",
    handler: changePassword,
    method: "POST",
    url: "/api/account/password",
    apiPath: "/api/v1/users/me/password",
    body: { current_password: "old-password-1", new_password: "new-password-2" },
  },
  {
    name: "delete account",
    handler: deleteAccount,
    method: "DELETE",
    url: "/api/account",
    apiPath: "/api/v1/users/me",
    body: { password: "old-password-1" },
  },
] as const;

type Case = (typeof CASES)[number];

function call(
  c: Case,
  { body = c.body as unknown, cookie = SESSION, headers = {} as Record<string, string> } = {},
): Promise<Response> {
  const request = new NextRequest(`${ORIGIN}${c.url}`, {
    method: c.method,
    headers: {
      origin: ORIGIN,
      "content-type": "application/json",
      ...(cookie ? { cookie } : {}),
      ...headers,
    },
    body: body === undefined ? undefined : typeof body === "string" ? body : JSON.stringify(body),
  });
  return (c.handler as (r: NextRequest) => Promise<Response>)(request);
}

/** The API's answers by "METHOD path". A call not listed is a test failure. */
function api(answers: Record<string, () => Response>): void {
  fetchMock.mockImplementation(async (url, init) => {
    const key = `${init?.method ?? "GET"} ${new URL(String(url)).pathname}`;
    const answer = answers[key];
    if (!answer) throw new Error(`unexpected call: ${key}`);
    return answer();
  });
}
const sent = () =>
  fetchMock.mock.calls.map(([url, init]) => ({
    key: `${init?.method ?? "GET"} ${new URL(String(url)).pathname}`,
    auth: new Headers(init?.headers).get("authorization"),
    type: new Headers(init?.headers).get("content-type"),
    body: init?.body as string | undefined,
  }));
const setCookies = (response: Response) => response.headers.getSetCookie().join("\n");
const refreshMap = () => (globalThis as { __rjrRefresh?: Map<string, unknown> }).__rjrRefresh;

beforeEach(() => {
  refreshMap()?.clear();
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
  vi.stubEnv("API_INTERNAL_URL", "http://api.test:8000");
  vi.stubEnv("APP_ORIGIN", ORIGIN);
});

describe.each(CASES)("$name", (c) => {
  const key = `${c.method} ${c.apiPath}`;

  it("refuses another origin and a missing one without calling the API", async () => {
    for (const origin of ["https://evil.example", ""]) {
      const response = await call(c, { headers: { origin } });

      expect(response.status).toBe(403);
      expect(setCookies(response)).toBe("");
    }
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("refuses a body that is not JSON, not an object, missing a field, or too big", async () => {
    const field = Object.keys(c.body)[0]!;
    const refused = [
      await call(c, { headers: { "content-type": "text/plain" } }),
      await call(c, { body: "{not json" }),
      await call(c, { body: [] }),
      await call(c, { body: { [field]: 123 } }), // a number, not a string
      await call(c, { body: { unrelated: "x" } }),
      await call(c, { body: { [field]: "x".repeat(20_000) } }),
    ];

    expect(refused.map((r) => r.status)).toEqual([415, 400, 400, 400, 400, 413]);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("needs a session and says so without calling the API", async () => {
    const response = await call(c, { cookie: "" });

    expect(response.status).toBe(401);
    expect(await response.json()).toEqual({ code: "not_signed_in" });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("passes on only the named fields, as the signed-in user, and then clears the session", async () => {
    api({ [key]: noContent });

    const response = await call(c, { body: { ...c.body, role: "admin", extra: "x" } });

    expect(response.status).toBe(204);
    expect(sent()).toEqual([
      { key, auth: "Bearer access-1", type: "application/json", body: JSON.stringify(c.body) },
    ]);
    const cookies = setCookies(response);
    expect(cookies).toMatch(/rjr_access=;/);
    expect(cookies).toMatch(/rjr_refresh=;/);
    expect(cookies.match(/Max-Age=0/g)).toHaveLength(2);
    expect(response.headers.get("cache-control")).toBe("no-store");
  });

  it("refreshes first when only the refresh cookie is left, and forgets that refresh afterwards", async () => {
    api({ "POST /api/v1/auth/refresh": () => json(200, TOKENS), [key]: noContent });

    const response = await call(c, { cookie: REFRESH_ONLY });

    expect(response.status).toBe(204);
    expect(sent().map((s) => s.key)).toEqual(["POST /api/v1/auth/refresh", key]);
    expect(sent()[1]!.auth).toBe("Bearer access-2");
    expect(refreshMap()?.size ?? 0).toBe(0); // a revoked pair must not be handed out again
  });

  it("tells a wrong password apart, keeps the session and keeps the cookies", async () => {
    api({ [key]: () => json(403, { detail: "The password is not correct.", code: "wrong_password" }) });

    const response = await call(c);

    expect(response.status).toBe(403);
    expect(await response.json()).toEqual({ code: "wrong_password" }); // not the API's own words
    expect(setCookies(response)).toBe("");
  });

  it("still hands over the new cookies when it refreshed and the call then failed", async () => {
    api({
      "POST /api/v1/auth/refresh": () => json(200, TOKENS),
      [key]: () => json(403, { detail: "x", code: "wrong_password" }),
    });

    const response = await call(c, { cookie: REFRESH_ONLY });

    expect(response.status).toBe(403);
    expect(setCookies(response)).toMatch(/rjr_access=access-2/);
    expect(setCookies(response)).toMatch(/rjr_refresh=refresh-2/);
  });

  it.each([
    [422, "password_unchanged", "password_unchanged"],
    [422, "validation_error", "invalid_password"],
    [429, "rate_limited", "rate_limited"],
    [500, "internal", "api_unavailable"],
  ])("maps the API's %i %s to %s", async (status, apiCode, code) => {
    api({ [key]: () => json(status, { detail: "words of the API", code: apiCode }) });

    const response = await call(c);

    expect(response.status).toBe(status === 500 ? 502 : status);
    expect(await response.json()).toEqual({ code });
    expect(setCookies(response)).toBe("");
  });

  it("ends the session when the API no longer knows it", async () => {
    api({
      [key]: () => json(401, { detail: "x", code: "authentication_failed" }),
      "POST /api/v1/auth/refresh": () => json(401, { detail: "x", code: "authentication_failed" }),
    });

    const response = await call(c);

    expect(response.status).toBe(401);
    expect(await response.json()).toEqual({ code: "session_ended" });
    expect(setCookies(response).match(/Max-Age=0/g)).toHaveLength(2);
  });

  it("never lets the API's own words reach the page", async () => {
    api({ [key]: () => json(403, { detail: "secret-detail-text", code: "wrong_password" }) });

    const response = await call(c);

    expect(await response.text()).not.toContain("secret-detail-text");
  });
});
