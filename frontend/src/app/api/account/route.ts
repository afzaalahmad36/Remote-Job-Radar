import type { NextRequest, NextResponse } from "next/server";

import { callAccount } from "@/lib/server/account";

export const dynamic = "force-dynamic";

/** Delete the account and everything it owns. The session goes with it. */
export function DELETE(request: NextRequest): Promise<NextResponse> {
  return callAccount(request, { method: "DELETE", path: "/api/v1/users/me", fields: ["password"] });
}
