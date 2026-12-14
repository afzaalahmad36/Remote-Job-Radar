// Server-side only: the two things a signed-in user does to their own account, which end the
// session. They are our own routes and not entries of the allow-list, because they have to clear
// the session cookies, and the allow-list only passes an answer on.
import type { NextRequest, NextResponse } from "next/server";

import { type ApiError, type ApiPath, apiFetch } from "@/lib/api/client";

import { readStrings } from "./body";
import { appOrigin, usesSecureCookies } from "./config";
import { clearedCookies, readSession, type SessionCookie, sessionCookies } from "./cookies";
import { hasAllowedOrigin } from "./origin";
import { forgetRefresh } from "./refresh";
import { apiFailure, done, failure } from "./respond";
import { callAsUser } from "./session";
import { visitorOf } from "./visitor";

export interface AccountCall {
  method: "POST" | "DELETE";
  path: ApiPath; // typed from openapi.json: a path the API does not have fails to build
  fields: readonly string[]; // the body fields to pass on; the browser's others are dropped
}

/**
 * What the page is told. The API's 403 here is always "wrong password" (the API never uses 403 for
 * these two calls for anything else), and its 422 is told apart by its own code.
 */
function accountFailure(error: ApiError, cookies: readonly SessionCookie[]): NextResponse {
  if (error.status === 403) return failure(403, "wrong_password", cookies);
  if (error.status === 422) {
    const code = error.code === "password_unchanged" ? "password_unchanged" : "invalid_password";
    return failure(422, code, cookies);
  }
  return apiFailure(error, cookies);
}

/** Make the call as the signed-in user; on success the session is over, so the cookies go. */
export async function callAccount(request: NextRequest, call: AccountCall): Promise<NextResponse> {
  if (!hasAllowedOrigin(request, appOrigin())) return failure(403, "forbidden_origin");
  const body = await readStrings(request, call.fields);
  if (!body.ok) return failure(body.status, body.code);
  const secure = usesSecureCookies();
  const session = readSession(request.cookies, secure);
  if (!session.access && !session.refresh) return failure(401, "not_signed_in");

  const result = await callAsUser(
    session,
    (token) =>
      apiFetch(call.path, {
        method: call.method,
        token,
        contentType: "application/json",
        body: JSON.stringify(body.values),
      }),
    visitorOf(request.headers),
  );
  if (result.kind === "ended") return failure(401, "session_ended", clearedCookies(secure));
  // A refresh on the way used up the old refresh token: its replacement must reach the browser
  // when the call failed (the session goes on), and must not be handed out again when it worked.
  const cookies = result.tokens ? sessionCookies(result.tokens, secure) : [];
  if (result.kind === "error") return accountFailure(result.error, cookies);
  for (const token of [session.refresh, result.tokens?.refresh_token]) {
    if (token) forgetRefresh(token); // so the shared refresh map cannot hand out a revoked pair
  }
  return done(clearedCookies(secure));
}
