import type { Metadata } from "next";

import { ResetPasswordForm } from "@/components/reset-password-form";

// Rendered for each request, so that the Content Security Policy nonce is on its scripts.
export const dynamic = "force-dynamic";

export const metadata: Metadata = { title: "Choose a new password · Remote Job Radar" };

export default function Page() {
  return <ResetPasswordForm />;
}
