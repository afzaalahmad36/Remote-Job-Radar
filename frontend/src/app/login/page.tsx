import { AuthForm } from "@/components/auth-form";
import { messageFor } from "@/lib/messages";
import { registrationOpen } from "@/lib/server/config";

export const dynamic = "force-dynamic";

// A fixed list: the address bar must not be able to put its own words on the page.
const NOTICES = new Set(["session_ended", "not_revoked", "password_changed", "account_deleted", "password_reset"]);

export default async function LoginPage({
  searchParams,
}: {
  searchParams: Promise<{ notice?: string | string[] }>;
}) {
  const { notice } = await searchParams;
  const known = typeof notice === "string" && NOTICES.has(notice);
  const shownNotice = known ? messageFor(notice) : undefined;
  return <AuthForm mode="login" notice={shownNotice} canRegister={registrationOpen()} />;
}
