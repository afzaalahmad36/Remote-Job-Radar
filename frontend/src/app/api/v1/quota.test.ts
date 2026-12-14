// @vitest-environment node
// What the forwarding route tells the page when the API refuses because of a limit.
import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PATCH, POST } from "./[...path]/route";

const ORIGIN = "http://127.0.0.1:3000";
const SESSION = "rjr_access=access-1; rjr_refresh=refresh-1";
const ID = "3f2b8c1e-9a4d-4e6f-8b2a-1c5d7e9f0a3b";
const fetchMock = vi.fn<typeof fetch>();
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });

const WORDS = "You have reached the limit of 20 sources. Delete one to add another.";
const QUOTA = { detail: WORDS, code: "quota_exceeded", quota: "sources", limit: 20 };

function send(handler: typeof POST, path: string[], body: unknown) {
  const request = new NextRequest(`${ORIGIN}/api/v1/${path.join("/")}`, {
    method: handler === POST ? "POST" : "PATCH",
    headers: { origin: ORIGIN, cookie: SESSION, "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  return handler(request, { params: Promise.resolve({ path }) });
}

beforeEach(() => {
  (globalThis as { __rjrRefresh?: Map<string, unknown> }).__rjrRefresh?.clear();
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
  vi.stubEnv("API_INTERNAL_URL", "http://api.test:8000");
  vi.stubEnv("APP_ORIGIN", ORIGIN);
});

describe.each([
  ["adding a source", ["sources"], { type: "rss", name: "x", config: { url: "https://e.com/f" } }],
  ["tracking a job", ["applications"], { job_id: ID }],
])("%s", (_name, path, body) => {
  it("tells the page a limit was reached, with the API's sentence", async () => {
    fetchMock.mockResolvedValueOnce(json(409, QUOTA));

    const response = await send(POST, path, body);

    expect(response.status).toBe(409);
    expect(await response.json()).toEqual({ code: "quota_exceeded", message: WORDS });
  });

  it("keeps every other 409 a plain conflict and passes no text on", async () => {
    for (const code of ["duplicate_source", "already_tracked", "conflict"]) {
      fetchMock.mockResolvedValueOnce(json(409, { detail: "secret-detail", code }));

      const response = await send(POST, path, body);

      expect(response.status).toBe(409);
      expect(await response.text()).toBe(JSON.stringify({ code: "conflict" }));
    }
  });

  it("cuts a very long sentence, and ignores one that is not text", async () => {
    fetchMock.mockResolvedValueOnce(json(409, { ...QUOTA, detail: "x".repeat(500) }));
    fetchMock.mockResolvedValueOnce(json(409, { ...QUOTA, detail: { nested: "object" } }));

    const long = await send(POST, path, body);
    const odd = await send(POST, path, body);

    expect(((await long.json()) as { message: string }).message).toHaveLength(200);
    expect(await odd.json()).toEqual({ code: "conflict" }); // no sentence: the plain answer
  });
});

describe("a limit on a call that has none", () => {
  it("is not passed on with its text: only the two calls that can be refused for a limit are", async () => {
    fetchMock.mockResolvedValueOnce(json(409, QUOTA));

    const response = await send(PATCH, ["sources", ID], { name: "y" });

    expect(await response.json()).toEqual({ code: "conflict" });
  });
});
