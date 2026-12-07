// @vitest-environment node
import { existsSync, readdirSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

import { forwardTarget } from "@/lib/server/allowlist";

// The API serves /docs, /redoc and /openapi.json only outside production. The web app is the only
// thing a visitor reaches, so it must not carry them either: no page, no route, no public file,
// and no way to forward them to the API.
const HIDDEN = ["docs", "redoc", "openapi.json"];
const ROOT = path.resolve(__dirname, "..");

function names(dir: string): string[] {
  if (!existsSync(dir)) return []; // there is no public/ folder today
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) =>
    entry.isDirectory()
      ? [entry.name, ...names(path.join(dir, entry.name))]
      : [entry.name],
  );
}

describe("the API's documentation pages", () => {
  it("have no page, route or file in the web app", () => {
    const found = [
      ...names(path.join(ROOT, "src", "app")),
      ...names(path.join(ROOT, "public")),
    ];

    for (const hidden of HIDDEN) {
      expect(found).not.toContain(hidden);
    }
  });

  it.each(HIDDEN)("cannot be forwarded to the API as %s", (hidden) => {
    expect(forwardTarget("GET", [hidden])).toBeNull();
  });
});
