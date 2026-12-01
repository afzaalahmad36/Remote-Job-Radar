// @vitest-environment node
// Request bodies through the forwarding route, with a fake FastAPI behind `fetch`. The "CV" here
// is a few invented bytes.
import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { DELETE, PATCH, POST, PUT } from "./[...path]/route";

const ORIGIN = "http://127.0.0.1:3000";
const SESSION = "rjr_access=access-1; rjr_refresh=refresh-1";
const SECRET = "UNIQUE-CV-MARKER";
const fetchMock = vi.fn<typeof fetch>();
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
const TOKENS = { access_token: "access-2", refresh_token: "refresh-2", expires_in: 1800 };

const MB = 1024 * 1024;
const bytes = (text: string) => new TextEncoder().encode(text);

function send(
  path: string[],
  body: BodyInit | undefined,
  headers: Record<string, string> = {},
  method: "PUT" | "DELETE" = "PUT",
) {
  const request = new NextRequest(`${ORIGIN}/api/v1/${path.join("/")}`, {
    method,
    headers: { origin: ORIGIN, cookie: SESSION, ...headers },
    body,
    ...{ duplex: "half" }, // needed for a streamed body
  });
  const handler = method === "PUT" ? PUT : DELETE;
  return handler(request, { params: Promise.resolve({ path }) });
}

const upload = (body: BodyInit, type = "text/plain", headers: Record<string, string> = {}) =>
  send(["cv"], body, { "content-type": type, ...headers });

/** What was sent to the API in call number `n`. */
const sent = (n = 0) => {
  const init = fetchMock.mock.calls[n]![1]!;
  return {
    text: new TextDecoder().decode(init.body as Uint8Array),
    type: new Headers(init.headers).get("content-type"),
    method: init.method,
  };
};

beforeEach(() => {
  (globalThis as { __rjrRefresh?: Map<string, unknown> }).__rjrRefresh?.clear();
  fetchMock.mockReset();
  fetchMock.mockImplementation(async () => json(200, { id: "x" }));
  vi.stubGlobal("fetch", fetchMock);
  vi.stubEnv("API_INTERNAL_URL", "http://api.test:8000");
  vi.stubEnv("APP_ORIGIN", ORIGIN);
});

describe("uploading a CV", () => {
  it.each(["text/plain", "application/pdf", "application/octet-stream"])(
    "passes the bytes on unchanged as %s",
    async (type) => {
      const response = await upload(bytes(`${SECRET} é`), type);

      expect(response.status).toBe(200);
      expect(sent()).toEqual({ text: `${SECRET} é`, type, method: "PUT" });
    },
  );

  it("drops parameters of the content type", async () => {
    await upload(bytes("a"), "Text/Plain; charset=utf-8; name=my-cv.txt");

    expect(sent().type).toBe("text/plain");
  });

  it.each(["multipart/form-data; boundary=x", "application/json", "text/html", ""])(
    "refuses the content type %j",
    async (type) => {
      const response = await upload(bytes("a"), type);

      expect(response.status).toBe(415);
      expect(fetchMock).not.toHaveBeenCalled();
    },
  );

  it("takes exactly the limit and not one byte more", async () => {
    expect((await upload(new Uint8Array(2 * MB))).status).toBe(200);

    expect((await upload(new Uint8Array(2 * MB + 1))).status).toBe(413);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("counts the bytes of a body that does not say how long it is", async () => {
    let chunks = 0;
    const endless = new ReadableStream<Uint8Array>({
      pull(controller) {
        chunks += 1;
        controller.enqueue(new Uint8Array(MB));
      },
    });

    const response = await upload(endless);

    expect(response.status).toBe(413);
    expect(chunks).toBeLessThan(6); // it stopped reading
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("refuses by the declared length before reading", async () => {
    const response = await upload(bytes("a"), "text/plain", { "content-length": `${3 * MB}` });

    expect(response.status).toBe(413);
  });

  it("sends the same bytes again after a refresh", async () => {
    fetchMock
      .mockResolvedValueOnce(json(401, {}))
      .mockResolvedValueOnce(json(200, TOKENS))
      .mockResolvedValueOnce(json(200, { id: "x" }));

    const response = await upload(bytes(SECRET));

    expect(response.status).toBe(200);
    expect(sent(0).text).toBe(SECRET);
    expect(sent(2).text).toBe(SECRET);
    expect(response.headers.getSetCookie().join()).toContain("rjr_refresh=refresh-2");
  });

  it("needs our own origin and a session, and reads nothing without them", async () => {
    expect((await upload(bytes("a"), "text/plain", { origin: "https://x.example" })).status).toBe(
      403,
    );
    expect((await upload(bytes("a"), "text/plain", { cookie: "" })).status).toBe(401);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it.each([
    [413, "cv_too_large"],
    [415, "cv_unsupported_type"],
    [422, "cv_unreadable"],
    [503, "cv_busy"],
  ])("passes on the API's message for %i %s", async (status, code) => {
    fetchMock.mockResolvedValue(json(status, { code, detail: "A fixed phrase." }));

    const response = await upload(bytes("a"));

    expect(response.status).toBe(status);
    expect(await response.json()).toEqual({ code, message: "A fixed phrase." });
  });

  it("shortens a long message, and passes none for any other error", async () => {
    fetchMock.mockResolvedValueOnce(json(422, { code: "cv_unreadable", detail: "x".repeat(999) }));
    const long = (await (await upload(bytes("a"))).json()) as { message: string };
    fetchMock.mockResolvedValueOnce(json(422, { code: "validation_error", detail: SECRET }));
    const other = await upload(bytes("a"));

    expect(long.message).toHaveLength(200);
    expect(await other.json()).toEqual({ code: "invalid_input" });
  });

  it("never writes the CV to the console, even when things fail", async () => {
    const spies = (["log", "info", "warn", "error", "debug"] as const).map((level) =>
      vi.spyOn(console, level),
    );
    fetchMock.mockRejectedValueOnce(new TypeError(`failed to send ${SECRET}`));

    const response = await upload(bytes(SECRET));

    expect(await response.text()).not.toContain(SECRET);
    for (const spy of spies) expect(spy).not.toHaveBeenCalled();
  });
});

describe("adding and changing a source", () => {
  const ID = "3f2b8c1e-9a4d-4e6f-8b2a-1c5d7e9f0a3b";
  const call = (handler: typeof PATCH, method: string, path: string[], headers = {}) => {
    const request = new NextRequest(`${ORIGIN}/api/v1/${path.join("/")}`, {
      method,
      headers: { origin: ORIGIN, cookie: SESSION, "content-type": "application/json", ...headers },
      body: '{"is_active":false}',
    });
    return handler(request, { params: Promise.resolve({ path }) });
  };

  it.each([
    ["POST", POST, ["sources"]],
    ["PATCH", PATCH, ["sources", ID]],
  ])("passes a %s with its body on", async (method, handler, path) => {
    const response = await call(handler, method, path);

    expect(response.status).toBe(200);
    expect(sent()).toEqual({ text: '{"is_active":false}', type: "application/json", method });
  });

  it("refuses a PATCH from another origin", async () => {
    const response = await call(PATCH, "PATCH", ["sources", ID], { origin: "https://x.example" });

    expect(response.status).toBe(403);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it.each([
    [409, 409, "conflict"],
    [422, 422, "invalid_input"],
    [429, 429, "rate_limited"],
  ])("turns the API's %i into %i %s, without its text", async (upstream, status, code) => {
    fetchMock.mockResolvedValue(json(upstream, { code: "x", detail: "words from the API" }));

    const response = await call(POST, "POST", ["sources"]);

    expect(response.status).toBe(status);
    expect(await response.json()).toEqual({ code });
  });
});

describe("the JSON calls and delete", () => {
  it.each([[["cv", "skills"]], [["preferences"]]])("take JSON only for %j", async (path) => {
    const good = await send(path, '{"a":1}', { "content-type": "application/json" });
    const wrong = await send(path, "a=1", { "content-type": "text/plain" });
    const big = await send(path, "x".repeat(40_000), { "content-type": "application/json" });

    expect([good.status, wrong.status, big.status]).toEqual([200, 415, 413]);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("never pass on an API message", async () => {
    fetchMock.mockResolvedValue(json(422, { code: "cv_unreadable", detail: SECRET }));

    const response = await send(["preferences"], "{}", { "content-type": "application/json" });

    expect(await response.text()).not.toContain(SECRET);
  });

  it("answers a delete without a body, and sends none", async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));

    const response = await send(["cv"], "ignored", {}, "DELETE");

    expect(response.status).toBe(204);
    expect(response.headers.get("cache-control")).toBe("no-store");
    expect(fetchMock.mock.calls[0]![1]!.body).toBeUndefined();
  });
});
