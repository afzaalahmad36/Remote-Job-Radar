import type { NextRequest, NextResponse } from "next/server";

import { forwardEmailFlow } from "@/lib/server/email-flow";
import { checkYourEmail } from "@/lib/server/respond";

export const dynamic = "force-dynamic";

/** Send a reset link. The answer is the same for every address. */
export async function POST(request: NextRequest): Promise<NextResponse> {
  return forwardEmailFlow(request, {
    path: "/api/v1/auth/forgot-password",
    fields: ["email"],
    codes: { 429: "email_rate_limited" },
    success: checkYourEmail,
  });
}
