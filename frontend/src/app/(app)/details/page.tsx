import type { Metadata } from "next";

import { ProfileForm } from "@/components/profile-form";
import { pageTitle } from "@/components/ui/styles";

export const metadata: Metadata = { title: "My details · Remote Job Radar" };

export default function DetailsPage() {
  return (
    <main className="mx-auto max-w-3xl px-4 py-8 sm:py-10">
      <h1 className={pageTitle}>My details</h1>
      <p className="mt-2 text-muted">
        What job forms keep asking for. Save it once, then copy each answer into the form. Every
        field is optional, and nothing is ever sent for you.
      </p>
      <p className="mt-2 text-sm text-muted">
        Stored as you type it. Email drafts are signed with your name and links; nothing else here
        is used for drafts, and none of it for scores. Do not put passwords or ID numbers here.
      </p>
      <div className="mt-6">
        <ProfileForm />
      </div>
    </main>
  );
}
