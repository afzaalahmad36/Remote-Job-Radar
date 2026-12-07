// @vitest-environment node
import { describe, expect, it, vi } from "vitest";

import { visitorOf } from "./visitor";

const SECRET = "proxy-secret-for-tests-0123456789abcdef";

function behind(count: string, secret = SECRET) {
  vi.stubEnv("TRUSTED_PROXY_COUNT", count);
  vi.stubEnv("PROXY_SHARED_SECRET", secret);
}
const forwardedFor = (value: string) => new Headers({ "x-forwarded-for": value });
const named = (address: string) => ({ "X-Client-IP": address, "X-Proxy-Secret": SECRET });

describe("visitorOf", () => {
  it.each(["", "0"])("believes no header when the proxy count is %j", (count) => {
    behind(count);

    expect(visitorOf(forwardedFor("203.0.113.7"))).toEqual({});
  });

  it.each([
    ["1", "203.0.113.7", "203.0.113.7"],
    ["1", "198.51.100.1, 203.0.113.7", "203.0.113.7"], // the first one was sent by the visitor
    ["2", "198.51.100.1, 203.0.113.7, 10.0.0.2", "203.0.113.7"],
    ["1", "2001:db8::1", "2001:db8::1"],
  ])("with %s proxies reads %j as %s", (count, chain, address) => {
    behind(count);

    expect(visitorOf(forwardedFor(chain))).toEqual(named(address));
  });

  it.each([
    ["2", "203.0.113.7"], // shorter than the proxies in front: something was bypassed
    ["1", ""],
    ["1", "unknown"],
    ["1", "203.0.113.7, "],
    ["1", "203.0.113.7:443"],
  ])("with %s proxies sends nothing for %j", (count, chain) => {
    behind(count);

    expect(visitorOf(forwardedFor(chain))).toEqual({});
  });

  it("ignores addresses and secrets a visitor wrote into their own headers", () => {
    behind("1");
    const headers = new Headers({
      "x-forwarded-for": "198.51.100.9, 203.0.113.7", // the proxy appended the real address last
      "x-client-ip": "192.0.2.66", // sent by the visitor: must never reach the API
      "x-proxy-secret": "guess",
    });

    expect(visitorOf(headers)).toEqual(named("203.0.113.7"));
  });

  it("sends nothing without the header", () => {
    behind("1");

    expect(visitorOf(new Headers())).toEqual({});
  });

  it.each([
    ["one", SECRET, "TRUSTED_PROXY_COUNT"],
    ["-1", SECRET, "TRUSTED_PROXY_COUNT"],
    ["1", "", "PROXY_SHARED_SECRET"],
    ["1", "short", "PROXY_SHARED_SECRET"],
    ["1", `${SECRET} `, "PROXY_SHARED_SECRET"],
  ])("refuses count %j with secret %j", (count, secret, setting) => {
    behind(count, secret);

    expect(() => visitorOf(forwardedFor("203.0.113.7"))).toThrow(setting);
  });
});
