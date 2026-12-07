// Server-side only. Settings of the web app itself (`API_INTERNAL_URL` is read by the API client).

const LOOPBACK_HOSTS = new Set(["localhost", "127.0.0.1", "[::1]"]);

/**
 * The one address the site is opened at, such as `http://127.0.0.1:3000`. The CSRF check compares
 * the browser's `Origin` header with it, and https turns on Secure cookies.
 *
 * Read on every call, not at import time: `next build` imports modules without these settings.
 */
export function appOrigin(): string {
  const value = process.env.APP_ORIGIN;
  if (!value) throw new Error("APP_ORIGIN is not set");
  const url = URL.canParse(value) ? new URL(value) : null;
  // Exactly an origin (no path, no trailing slash), because it is compared as a string.
  if (!url || url.origin !== value || !["http:", "https:"].includes(url.protocol)) {
    throw new Error("APP_ORIGIN must look like https://example.com, with nothing after the host");
  }
  // Without https the session cookies would cross the network in clear text.
  if (url.protocol === "http:" && !LOOPBACK_HOSTS.has(url.hostname)) {
    throw new Error("APP_ORIGIN must use https unless it is this machine");
  }
  return value;
}

export function usesSecureCookies(): boolean {
  return appOrigin().startsWith("https://");
}

/**
 * Whether new accounts may be created. Unset or blank is open (local use); `false` closes it.
 * The API makes the real decision (it answers 403 `registration_closed`): this only lets the pages
 * stop offering a form that cannot work. docker-compose passes the same value to both.
 */
export function registrationOpen(): boolean {
  const value = (process.env.REGISTRATION_ENABLED ?? "").trim();
  if (value === "" || value === "true") return true;
  if (value === "false") return false;
  throw new Error("REGISTRATION_ENABLED must be true or false");
}

const HSTS_DEFAULT_SECONDS = 300; // 5 minutes: a mistake on a first deploy is gone quickly
const HSTS_MAX_SECONDS = 31_536_000; // one year, the longest we allow

/**
 * How long a browser is told to use only https for this site (`HSTS_MAX_AGE_SECONDS`). Unset or
 * blank is 5 minutes, on purpose: HSTS cannot be taken back, so a new deployment starts short.
 * Raise it (31536000 is a year) only after https has been confirmed to work, including the
 * certificate renewing. 0 tells browsers to forget the rule.
 */
export function hstsMaxAgeSeconds(): number {
  const value = (process.env.HSTS_MAX_AGE_SECONDS ?? "").trim();
  if (value === "") return HSTS_DEFAULT_SECONDS;
  if (!/^[0-9]{1,8}$/.test(value) || Number(value) > HSTS_MAX_SECONDS) {
    throw new Error(`HSTS_MAX_AGE_SECONDS must be a whole number from 0 to ${HSTS_MAX_SECONDS}`);
  }
  return Number(value);
}

/**
 * Set when proxies stand in front of the web server: how many of them add to `X-Forwarded-For`,
 * and the secret the API shares with us, so that it believes the visitor's address we pass on.
 * Null by default. Only set the count when every request has to come through those proxies:
 * otherwise a visitor writes that header, and so chooses their own address.
 */
export function trustedProxy(): { count: number; secret: string } | null {
  const count = process.env.TRUSTED_PROXY_COUNT || "0";
  if (!/^[0-9]$/.test(count)) throw new Error("TRUSTED_PROXY_COUNT must be a number from 0 to 9");
  if (count === "0") return null;
  const secret = process.env.PROXY_SHARED_SECRET ?? "";
  // The API asks the same of it (app/core/config.py).
  if (!/^[!-~]{32,}$/.test(secret)) {
    throw new Error("PROXY_SHARED_SECRET must be at least 32 characters, without spaces");
  }
  return { count: Number(count), secret };
}
