import type { Metadata } from "next";

import { ApplicationsBoard } from "@/components/applications-board";

export const metadata: Metadata = { title: "Applications · Remote Job Radar" };

export default function ApplicationsPage() {
  return (
    // Wider than the other pages: six columns side by side.
    <main className="px-4 py-8">
      <h1 className="text-2xl font-semibold">Applications</h1>
      <p className="mt-2 text-sm text-slate-700">
        The jobs you are tracking. Nothing is sent from here: you apply yourself, then move the
        card.
      </p>
      <div className="mt-6">
        <ApplicationsBoard />
      </div>
    </main>
  );
}
