// Server-side only: telling the API which address a visitor came from. Without this it sees the web
// server's address for everyone, and all visitors share one sign-in limit.
import { isIP } from "node:net";

import { trustedProxy } from "./config";

/** Extra headers for the API's auth calls. Empty unless a trusted proxy is configured. */
export type Visitor = Record<string, string>;

/**
 * Each proxy adds the address it was called from to the END of `X-Forwarded-For`. So with N proxies
 * of our own, the visitor is the Nth entry from the end; whatever stands before it, the visitor
 * could have written themselves.
 */
export function visitorOf(headers: Headers): Visitor {
  const proxy = trustedProxy();
  if (!proxy) return {};
  const chain = (headers.get("x-forwarded-for") ?? "").split(",");
  const address = chain[chain.length - proxy.count]?.trim() ?? "";
  if (!isIP(address)) return {};
  return { "X-Client-IP": address, "X-Proxy-Secret": proxy.secret };
}
