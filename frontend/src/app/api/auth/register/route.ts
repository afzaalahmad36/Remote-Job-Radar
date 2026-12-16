import type { NextRequest, NextResponse } from "next/server";

import { ApiError } from "@/lib/api/client";
import { readCredentials } from "@/lib/server/body";
import { appOrigin, registrationOpen, usesSecureCookies } from "@/lib/server/config";
import { sessionCookies } from "@/lib/server/cookies";
import { hasAllowedOrigin } from "@/lib/server/origin";
import { apiFailure, checkYourEmail, done, failure } from "@/lib/server/respond";
import { logIn, postCredentials } from "@/lib/server/sign-in";
import { visitorOf } from "@/lib/server/visitor";

export const dynamic = "force-dynamic";

/**
 * Create the account, then sign in with it. A server with email set up answers 202 instead: the
 * address has to be confirmed first, so there is nothing to sign in to yet.
 */
export async function POST(request: NextRequest): Promise<NextResponse> {
  if (!hasAllowedOrigin(request, appOrigin())) return failure(403, "forbidden_origin");
  // Before anything is read or sent: the answer is the same whatever the visitor typed.
  if (!registrationOpen()) return failure(403, "registration_closed");
  const body = await readCredentials(request);
  if (!body.ok) return failure(body.status, body.code);
  const visitor = visitorOf(request.headers);
  try {
    const answer = await postCredentials("/api/v1/auth/register", body.credentials, visitor);
    if (answer.status === 202) return checkYourEmail();
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    if (error.status === 403) return failure(403, "registration_closed"); // the API says closed
    return error.status === 409 ? failure(409, "email_taken") : apiFailure(error);
  }
  try {
    return done(sessionCookies(await logIn(body.credentials, visitor), usesSecureCookies()));
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    // The account exists now, so "try registering again" would be the wrong advice.
    return failure(502, "registered_not_signed_in");
  }
}
