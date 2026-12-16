// @vitest-environment node
// The routes behind the links we email, called directly, with a fake FastAPI behind `fetch`.
import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { POST as forgot } from "./auth/forgot-password/route";
import { POST as login } from "./auth/login/route";
import { POST as register } from "./auth/register/route";
import { POST as resend } from "./auth/resend-verification/route";
import { POST as reset } from "./auth/reset-password/route";
import { POST as verify } from "./auth/verify/route";

const ORIGIN = "http://127.0.0.1:3000";
const SECRET = "proxy-secret-for-tests-0123456789abcdef";
const EMAIL = "a@example.com";
const fetchMock = vi.fn<typeof fetch>();
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });

function post(body: unknown, headers: Record<string, string> = {}): NextRequest {
  return new NextRequest(`${ORIGIN}/api/auth/x`, {
    method: "POST",
    headers: { origin: ORIGIN, "content-type": "application/json", ...headers },
    body: JSON.stringify(body),
  });
}

const sentPath = () => new URL(String(fetchMock.mock.calls[0]![0])).pathname;
const sentBody = () => JSON.parse(String(fetchMock.mock.calls[0]![1]!.body));

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
  vi.stubEnv("API_INTERNAL_URL", "http://api.test:8000");
  vi.stubEnv("APP_ORIGIN", ORIGIN);
});

const ROUTES = [
  { name: "verify", handler: verify, body: { token: "t" }, ok: 204 },
  { name: "reset-password", handler: reset, body: { token: "t", new_password: "p".repeat(12) }, ok: 204 },
  { name: "resend-verification", handler: resend, body: { email: EMAIL }, ok: 202 },
  { name: "forgot-password", handler: forgot, body: { email: EMAIL }, ok: 202 },
];

describe.each(ROUTES)("POST /api/auth/$name", ({ name, handler, body, ok }) => {
  it("passes on the named fields only, and answers with no cookie and no API text", async () => {
    fetchMock.mockResolvedValue(
      ok === 204 ? new Response(null, { status: 204 }) : json(202, { status: "x", leak: "y" }),
    );

    const response = await handler(post({ ...body, extra: "x" }));

    expect(response.status).toBe(ok);
    expect(await response.text()).toBe(ok === 204 ? "" : '{"status":"check_your_email"}');
    expect(response.headers.get("cache-control")).toBe("no-store");
    expect(response.headers.getSetCookie()).toEqual([]);
    expect(sentPath()).toBe(`/api/v1/auth/${name}`);
    expect(sentBody()).toEqual(body);
  });

  it("tells the API the visitor's address", async () => {
    vi.stubEnv("TRUSTED_PROXY_COUNT", "1");
    vi.stubEnv("PROXY_SHARED_SECRET", SECRET);
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));

    await handler(post(body, { "x-forwarded-for": "203.0.113.7", "x-client-ip": "192.0.2.1" }));

    const headers = new Headers(fetchMock.mock.calls[0]![1]!.headers);
    expect(headers.get("x-client-ip")).toBe("203.0.113.7");
    expect(headers.get("x-proxy-secret")).toBe(SECRET);
  });

  it.each([
    ["another origin", 403, { origin: "https://evil.example" }, body],
    ["no origin", 403, { origin: "" }, body],
    ["a form post", 415, { "content-type": "application/x-www-form-urlencoded" }, body],
    ["a missing field", 400, {}, {}],
  ])("refuses %s without calling the API", async (_case, status, headers, sent) => {
    const response = await handler(post(sent, headers));

    expect(response.status).toBe(status);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe("what a refusal from the API becomes", () => {
  it.each([
    ["verify", verify, 400, "invalid_token", 400, "invalid_token"],
    ["reset", reset, 400, "invalid_token", 400, "invalid_token"],
    ["reset", reset, 422, "validation_error", 422, "invalid_password"],
    ["forgot", forgot, 503, "email_unavailable", 503, "email_unavailable"],
    ["forgot", forgot, 503, "database_unavailable", 502, "api_unavailable"],
    ["forgot", forgot, 429, "rate_limited", 429, "email_rate_limited"],
    ["resend", resend, 429, "rate_limited", 429, "email_rate_limited"],
    ["resend", resend, 422, "validation_error", 422, "invalid_input"],
    ["verify", verify, 500, "boom", 502, "api_unavailable"],
  ])("%s: %i %s is %i %s", async (_name, handler, upstream, apiCode, status, code) => {
    fetchMock.mockResolvedValue(json(upstream, { code: apiCode, detail: "words from the API" }));
    const body = { token: "t", new_password: "p".repeat(12), email: EMAIL };

    const response = await handler(post(body));

    expect(response.status).toBe(status);
    expect(await response.json()).toEqual({ code });
  });
});

describe("with email set up", () => {
  const credentials = { email: EMAIL, password: "long-enough-password" };

  it("sign-up answers 202, signs nobody in and sets no cookie", async () => {
    fetchMock.mockResolvedValue(json(202, { status: "check_your_email" }));

    const response = await register(post(credentials));

    expect(response.status).toBe(202);
    expect(await response.json()).toEqual({ status: "check_your_email" });
    expect(response.headers.getSetCookie()).toEqual([]);
    expect(fetchMock).toHaveBeenCalledTimes(1); // no sign-in call
  });

  it("sign-in of an unconfirmed address says so", async () => {
    fetchMock.mockResolvedValue(json(403, { code: "email_not_verified", detail: "x" }));

    const response = await login(post(credentials));

    expect(response.status).toBe(403);
    expect(await response.json()).toEqual({ code: "email_not_verified" });
    expect(response.headers.getSetCookie()).toEqual([]);
  });
});
