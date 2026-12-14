import type { NextRequest, NextResponse } from "next/server";

import { callAccount } from "@/lib/server/account";

export const dynamic = "force-dynamic";

/** Change the password. Every session ends, this one included: the page then goes to sign-in. */
export function POST(request: NextRequest): Promise<NextResponse> {
  return callAccount(request, {
    method: "POST",
    path: "/api/v1/users/me/password",
    fields: ["current_password", "new_password"],
  });
}
