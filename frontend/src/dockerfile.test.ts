// The image must be built the way the app is developed and tested.
import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

// Vitest runs from the frontend folder.
const read = (name: string) => readFileSync(name, "utf8");

describe("the web image", () => {
  it("uses the Node version of .nvmrc in every stage", () => {
    const version = read(".nvmrc").trim();
    const images = [...read("Dockerfile").matchAll(/^FROM (node:\S+)/gm)].map((m) => m[1]);

    expect(images).toEqual([`node:${version}-slim`, `node:${version}-slim`]);
  });

  it("does not run as root", () => {
    expect(read("Dockerfile")).toMatch(/^USER node$/m);
  });

  it("keeps local settings out of the build", () => {
    const ignored = read(".dockerignore").split(/\r?\n/);

    expect(ignored).toEqual(expect.arrayContaining([".env", ".env.*"]));
  });
});
