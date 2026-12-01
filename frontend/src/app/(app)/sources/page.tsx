import type { Metadata } from "next";

import { SourcesPanel } from "@/components/sources-panel";

export const metadata: Metadata = { title: "Sources · Remote Job Radar" };

export default function SourcesPage() {
  return (
    <main className="mx-auto max-w-2xl px-4 py-8">
      <h1 className="text-2xl font-semibold">Sources</h1>
      <p className="mt-2 text-sm text-slate-700">The job feeds your matches come from.</p>
      <div className="mt-6">
        <SourcesPanel />
      </div>
    </main>
  );
}
