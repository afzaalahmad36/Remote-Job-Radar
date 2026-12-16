import type { NextRequest, NextResponse } from "next/server";

import { forwardEmailFlow } from "@/lib/server/email-flow";
import { done } from "@/lib/server/respond";

export const dynamic = "force-dynamic";

/** Choose a new password with the token from a reset email. */
export async function POST(request: NextRequest): Promise<NextResponse> {
  return forwardEmailFlow(request, {
    path: "/api/v1/auth/reset-password",
    fields: ["token", "new_password"],
    codes: { 422: "invalid_password" },
    success: () => done(),
  });
}
