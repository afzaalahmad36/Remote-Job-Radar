import { describe, expect, it } from "vitest";

import { messageFor, UNAVAILABLE } from "./messages";

describe("messageFor", () => {
  it("knows our own codes", () => {
    expect(messageFor("wrong_password")).toBe("That password is not correct.");
  });

  it("takes the API's sentence for a limit, because only it knows which and how many", () => {
    const words = "You have reached the limit of 20 sources. Delete one to add another.";

    expect(messageFor("quota_exceeded", words)).toBe(words);
  });

  it("has a sentence of its own for a limit that came without one", () => {
    expect(messageFor("quota_exceeded")).toMatch(/reached a limit/);
    expect(messageFor("quota_exceeded", "")).toMatch(/reached a limit/);
  });

  it("ignores the API's sentence for every other code, so no other text can get through", () => {
    expect(messageFor("rate_limited", "secret text of the API")).toBe(
      "Too many attempts. Wait a few minutes and try again.",
    );
    expect(messageFor("not_a_code", "secret text of the API")).toBe(UNAVAILABLE);
    expect(messageFor(null, "secret text of the API")).toBe(UNAVAILABLE);
  });

  it("is not fooled by names every object has", () => {
    expect(messageFor("toString")).toBe(UNAVAILABLE);
  });
});
