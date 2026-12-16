// What the pages say for each code of our `/api` routes. Safe to use in the browser.

const MESSAGES: Record<string, string> = {
  invalid_credentials: "Wrong email or password.",
  email_taken: "An account with this email already exists. Sign in instead.",
  invalid_input: "Check the email address. The password needs 8 to 128 characters.",
  rate_limited: "Too many attempts. Wait a few minutes and try again.",
  registration_closed: "Sign-up is closed on this site. If you were given an account, sign in.",
  forbidden_origin: "Open the site at its configured address and try again.",
  registered_not_signed_in: "Your account was created. Please sign in.",
  email_not_verified: "Confirm your email first. We sent you a link.",
  invalid_token: "This link does not work. It may have expired or been used already.",
  email_unavailable: "Email is not set up on this server, so no link can be sent.",
  email_rate_limited: "Too many requests for an email. Wait up to an hour and try again.",
  password_reset: "Your password was changed. Sign in with the new one.",
  session_ended: "Your session ended. Please sign in again.",
  // Only when the API's own sentence did not come with it (see `messageFor`).
  quota_exceeded: "You have reached a limit on your account. Delete one to add another.",
  wrong_password: "That password is not correct.",
  password_unchanged: "Choose a password that is different from the current one.",
  invalid_password: "The new password needs 8 to 128 characters.",
  password_mismatch: "The two new passwords are not the same.",
  password_changed: "Your password was changed and you were signed out everywhere. Sign in again.",
  account_deleted: "Your account and everything in it were deleted.",
  not_revoked:
    "You are signed out here, but the server could not be reached to end the session there.",
};

export const UNAVAILABLE = "The service is not available right now. Try again shortly.";

/**
 * `message` is the API's own sentence, passed on only for a limit (`quota_exceeded`): it names the
 * limit ("...limit of 20 sources..."), which this file cannot know. For every other code it is
 * ignored, so no other API text can reach a page through here.
 */
export function messageFor(code: unknown, message?: string): string {
  if (code === "quota_exceeded" && message) return message;
  // `hasOwn`, so a code such as "toString" cannot pick up something every object has.
  if (typeof code !== "string" || !Object.hasOwn(MESSAGES, code)) return UNAVAILABLE;
  return MESSAGES[code] ?? UNAVAILABLE;
}

/** The `code` of an error answer, or null if it has none. */
export async function errorCode(response: Response): Promise<string | null> {
  try {
    const { code } = (await response.json()) as { code?: unknown };
    return typeof code === "string" ? code : null;
  } catch {
    return null;
  }
}
