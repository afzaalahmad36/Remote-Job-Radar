// Browser side: the two calls that end the session. They go to our own `/api/account` routes (not
// through `callOurApi`, which is for `/api/v1`), because on success the server has cleared the
// cookies and the page must then go to the sign-in page.
import { errorCode } from "@/lib/messages";

export type AccountResult =
  | { kind: "done" }
  | { kind: "signed_out" } // the session was already over: nothing was changed
  | { kind: "error"; code: string | null }; // null: no answer, or one we cannot read

const SIGNED_OUT = new Set(["session_ended", "not_signed_in"]);

/** Where to go once it worked, with the sentence the sign-in page shows. */
export const AFTER_PASSWORD_CHANGE = "/login?notice=password_changed";
export const AFTER_DELETION = "/login?notice=account_deleted";
export const SESSION_OVER = "/login?notice=session_ended";

export async function sendAccountRequest(
  method: "POST" | "DELETE",
  url: "/api/account/password" | "/api/account",
  body: Record<string, string>,
): Promise<AccountResult> {
  try {
    const response = await fetch(url, {
      method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      cache: "no-store",
    });
    if (response.ok) return { kind: "done" };
    const code = await errorCode(response);
    return code && SIGNED_OUT.has(code) ? { kind: "signed_out" } : { kind: "error", code };
  } catch {
    return { kind: "error", code: null };
  }
}
