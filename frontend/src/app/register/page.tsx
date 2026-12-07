import Link from "next/link";

import { AuthForm } from "@/components/auth-form";
import { messageFor } from "@/lib/messages";
import { registrationOpen } from "@/lib/server/config";

export const dynamic = "force-dynamic";

export default function RegisterPage() {
  if (registrationOpen()) return <AuthForm mode="register" />;
  return (
    <main className="mx-auto max-w-sm px-4 py-12">
      <h1 className="text-2xl font-semibold">Sign-up is closed</h1>
      <p className="mt-3">{messageFor("registration_closed")}</p>
      <p className="mt-4">
        <Link className="underline" href="/login">
          Go to sign in
        </Link>
      </p>
    </main>
  );
}
