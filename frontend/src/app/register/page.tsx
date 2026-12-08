import Link from "next/link";

import { AuthForm } from "@/components/auth-form";
import { AuthShell } from "@/components/ui/auth-shell";
import { textLink } from "@/components/ui/styles";
import { messageFor } from "@/lib/messages";
import { registrationOpen } from "@/lib/server/config";

export const dynamic = "force-dynamic";

export default function RegisterPage() {
  if (registrationOpen()) return <AuthForm mode="register" />;
  return (
    <AuthShell title="Sign-up is closed" intro={messageFor("registration_closed")}>
      <p className="mt-6 text-sm">
        <Link className={textLink} href="/login">
          Go to sign in
        </Link>
      </p>
    </AuthShell>
  );
}
