import type { NextRequest, NextResponse } from "next/server";

import { forwardEmailFlow } from "@/lib/server/email-flow";
import { done } from "@/lib/server/respond";

export const dynamic = "force-dynamic";

/** Confirm an address with the token from its email. */
export async function POST(request: NextRequest): Promise<NextResponse> {
  return forwardEmailFlow(request, {
    path: "/api/v1/auth/verify",
    fields: ["token"],
    success: () => done(),
  });
}
