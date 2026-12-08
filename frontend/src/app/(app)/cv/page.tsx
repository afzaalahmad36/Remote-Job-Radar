import type { Metadata } from "next";

import { CvPanel } from "@/components/cv-panel";
import { pageTitle } from "@/components/ui/styles";

export const metadata: Metadata = { title: "Your CV · Remote Job Radar" };

export default function CvPage() {
  return (
    <main className="mx-auto max-w-3xl px-4 py-8 sm:py-10">
      <h1 className={pageTitle}>Your CV</h1>
      <p className="mt-2 text-muted">
        Your jobs are ranked against it. It is never sent to a language model service.
      </p>
      <div className="mt-6">
        <CvPanel />
      </div>
    </main>
  );
}
