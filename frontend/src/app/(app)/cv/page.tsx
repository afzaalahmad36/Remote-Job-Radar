import type { Metadata } from "next";

import { CvPanel } from "@/components/cv-panel";

export const metadata: Metadata = { title: "Your CV · Remote Job Radar" };

export default function CvPage() {
  return (
    <main className="mx-auto max-w-2xl px-4 py-8">
      <h1 className="text-2xl font-semibold">Your CV</h1>
      <p className="mt-2 text-sm text-slate-700">
        Your jobs are ranked against it. It is never sent to a language model service.
      </p>
      <div className="mt-6">
        <CvPanel />
      </div>
    </main>
  );
}
