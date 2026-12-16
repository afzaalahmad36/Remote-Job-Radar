// Server-side only: the four calls behind the links we email (confirm, send again, forgot, reset).
// Not on the forwarding allow-list: the visitor has no session, and these need their own checks.
import type { NextRequest, NextResponse } from "next/server";

import { ApiError, apiFetch } from "@/lib/api/client";

import { readStrings } from "./body";
import { appOrigin } from "./config";
import { hasAllowedOrigin } from "./origin";
import { apiFailure, failure } from "./respond";
import { visitorOf } from "./visitor";

interface EmailFlow {
  path:
    | "/api/v1/auth/verify"
    | "/api/v1/auth/resend-verification"
    | "/api/v1/auth/forgot-password"
    | "/api/v1/auth/reset-password";
  fields: readonly string[]; // all that is passed on from the browser
  /** Our own code for a status where the general one would give the wrong advice. */
  codes?: Record<number, string>;
  success: () => NextResponse; // built here: the API's body is never passed on
}

export async function forwardEmailFlow(
  request: NextRequest,
  { path, fields, codes, success }: EmailFlow,
): Promise<NextResponse> {
  if (!hasAllowedOrigin(request, appOrigin())) return failure(403, "forbidden_origin");
  const body = await readStrings(request, fields);
  if (!body.ok) return failure(body.status, body.code);
  try {
    await apiFetch(path, {
      method: "POST",
      visitor: visitorOf(request.headers),
      contentType: "application/json",
      body: JSON.stringify(body.values),
    });
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    // By the API's code, not the status: a 503 can also mean the database is down.
    if (error.code === "invalid_token") return failure(400, "invalid_token");
    if (error.code === "email_unavailable") return failure(503, "email_unavailable");
    const code = codes?.[error.status];
    return code ? failure(error.status, code) : apiFailure(error);
  }
  return success();
}
