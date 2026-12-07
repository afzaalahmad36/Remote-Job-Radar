// @vitest-environment node
import { describe, expect, it, vi } from "vitest";

import { appOrigin, hstsMaxAgeSeconds, registrationOpen, usesSecureCookies } from "./config";

const set = (value: string) => vi.stubEnv("APP_ORIGIN", value);

describe("appOrigin", () => {
  it.each([
    ["http://127.0.0.1:3000", false],
    ["http://localhost:3000", false],
    ["http://[::1]:3000", false],
    ["https://jobs.example.com", true],
  ])("accepts %s", (value, secure) => {
    set(value);

    expect(appOrigin()).toBe(value);
    expect(usesSecureCookies()).toBe(secure);
  });

  it.each([
    "",
    "jobs.example.com",
    "https://jobs.example.com/",
    "https://jobs.example.com/app",
    "ftp://jobs.example.com",
    "http://jobs.example.com",
    "http://localhost.example.com:3000",
  ])("refuses %j", (value) => {
    set(value);

    expect(() => appOrigin()).toThrow("APP_ORIGIN");
  });
});

describe("hstsMaxAgeSeconds", () => {
  it.each([
    [undefined, 300],
    ["", 300],
    ["  ", 300],
    ["0", 0],
    ["86400", 86400],
    ["31536000", 31536000],
  ])("reads %j as %s seconds", (value, expected) => {
    vi.stubEnv("HSTS_MAX_AGE_SECONDS", value);

    expect(hstsMaxAgeSeconds()).toBe(expected);
  });

  it.each(["abc", "-1", "1.5", "1e6", "31536001", "300 seconds", "999999999"])(
    "refuses %j, so a typo cannot leave a browser pinned for years",
    (value) => {
      vi.stubEnv("HSTS_MAX_AGE_SECONDS", value);

      expect(() => hstsMaxAgeSeconds()).toThrow("HSTS_MAX_AGE_SECONDS");
    },
  );
});

describe("registrationOpen", () => {
  it.each([
    [undefined, true],
    ["", true],
    ["true", true],
    ["false", false],
  ])("reads %j as open = %s", (value, open) => {
    vi.stubEnv("REGISTRATION_ENABLED", value);

    expect(registrationOpen()).toBe(open);
  });

  it("refuses anything else, so a typo cannot silently leave sign-up open", () => {
    vi.stubEnv("REGISTRATION_ENABLED", "no");

    expect(() => registrationOpen()).toThrow("REGISTRATION_ENABLED");
  });
});
