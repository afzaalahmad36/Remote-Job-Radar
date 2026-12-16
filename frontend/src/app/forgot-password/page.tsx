import type { Metadata } from "next";

import { ForgotPasswordForm } from "@/components/forgot-password-form";

// Rendered for each request, so that the Content Security Policy nonce is on its scripts.
export const dynamic = "force-dynamic";

export const metadata: Metadata = { title: "Forgot password · Remote Job Radar" };

export default function Page() {
  return <ForgotPasswordForm />;
}
