// The one door from the browser to the API: only what the allow-list names, as the signed-in user.
import type { NextRequest, NextResponse } from "next/server";

import { type ApiError, apiFetch } from "@/lib/api/client";
import { type BodyRule, forwardTarget } from "@/lib/server/allowlist";
import { mediaType, readLimited } from "@/lib/server/body";
import { appOrigin, usesSecureCookies } from "@/lib/server/config";
import {
  clearedCookies,
  readSession,
  type SessionCookie,
  sessionCookies,
} from "@/lib/server/cookies";
import { hasAllowedOrigin } from "@/lib/server/origin";
import { apiFailure, done, failure, jsonText } from "@/lib/server/respond";
import { callAsUser } from "@/lib/server/session";
import { visitorOf } from "@/lib/server/visitor";

export const dynamic = "force-dynamic";

type Context = { params: Promise<{ path: string[] }> };
type Method = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

interface Payload {
  body: Uint8Array<ArrayBuffer>;
  contentType: string;
}

/** The body this rule allows, kept in memory so that a retry can send it again. */
async function readPayload(
  request: NextRequest,
  rule: BodyRule,
): Promise<Payload | NextResponse> {
  const contentType = mediaType(request);
  if (!rule.types.includes(contentType)) return failure(415, "unsupported_type");
  const body = await readLimited(request, rule.maxBytes);
  return body ? { body, contentType } : failure(413, "too_large");
}

function errorAnswer(error: ApiError, rule: BodyRule | undefined, cookies: SessionCookie[]) {
  if (rule?.apiMessages?.includes(error.code) && typeof error.detail === "string") {
    return failure(error.status, error.code, cookies, error.detail);
  }
  return apiFailure(error, cookies);
}

async function forward(
  method: Method,
  request: NextRequest,
  context: Context,
): Promise<NextResponse> {
  // Lets GET through; every other method must come from our own pages.
  if (!hasAllowedOrigin(request, appOrigin())) return failure(403, "forbidden_origin");
  const segments = (await context.params).path;
  const target = forwardTarget(method, segments, request.nextUrl.searchParams);
  if (!target) return failure(404, "not_found");
  const secure = usesSecureCookies();
  const session = readSession(request.cookies, secure);
  // Checked before the body is read: a visitor without a session uploads nothing.
  if (!session.access && !session.refresh) return failure(401, "not_signed_in");

  let payload: Payload | undefined;
  if (target.body) {
    const read = await readPayload(request, target.body);
    if (!("contentType" in read)) return read;
    payload = read;
  }
  const result = await callAsUser(
    session,
    (token) =>
      apiFetch(target.path, { method, token, timeoutMs: target.body?.timeoutMs, ...payload }),
    visitorOf(request.headers),
  );
  if (result.kind === "ended") return failure(401, "session_ended", clearedCookies(secure));
  // Written even on failure: after a refresh the old token is used up.
  const cookies = result.tokens ? sessionCookies(result.tokens, secure) : [];
  if (result.kind === "error") return errorAnswer(result.error, target.body, cookies);
  if (result.response.status === 204) return done(cookies);
  try {
    return jsonText(result.response.status, await result.response.text(), cookies);
  } catch {
    return failure(502, "api_unavailable", cookies); // the answer broke off
  }
}

export const GET = (request: NextRequest, context: Context) => forward("GET", request, context);
export const POST = (request: NextRequest, context: Context) => forward("POST", request, context);
export const PUT = (request: NextRequest, context: Context) => forward("PUT", request, context);
export const PATCH = (request: NextRequest, context: Context) =>
  forward("PATCH", request, context);
export const DELETE = (request: NextRequest, context: Context) =>
  forward("DELETE", request, context);
