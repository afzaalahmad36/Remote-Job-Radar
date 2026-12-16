import type { Metadata } from "next";

import { VerifyEmail } from "@/components/verify-email";

// Rendered for each request, so that the Content Security Policy nonce is on its scripts.
export const dynamic = "force-dynamic";

export const metadata: Metadata = { title: "Confirm your email · Remote Job Radar" };

export default function Page() {
  return <VerifyEmail />;
}
