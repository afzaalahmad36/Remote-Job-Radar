import type { Metadata } from "next";

import { SourcesPanel } from "@/components/sources-panel";
import { pageTitle } from "@/components/ui/styles";

export const metadata: Metadata = { title: "Sources · Remote Job Radar" };

export default function SourcesPage() {
  return (
    <main className="mx-auto max-w-6xl px-4 py-8 sm:py-10">
      <h1 className={pageTitle}>Sources</h1>
      <p className="mt-2 text-muted">The companies and job feeds your matches come from.</p>
      <div className="mt-6">
        <SourcesPanel />
      </div>
    </main>
  );
}
