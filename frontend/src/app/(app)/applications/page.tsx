import type { Metadata } from "next";

import { ApplicationsBoard } from "@/components/applications-board";
import { pageTitle } from "@/components/ui/styles";

export const metadata: Metadata = { title: "Applications · Remote Job Radar" };

export default function ApplicationsPage() {
  return (
    // As wide as the top bar: from 1280px the six columns share it; below, they scroll sideways.
    <main className="mx-auto max-w-7xl px-4 py-8 sm:py-10">
      <h1 className={pageTitle}>Applications</h1>
      <p className="mt-2 text-muted">
        The jobs you are tracking. Nothing is sent from here: you apply yourself, then move the
        card.
      </p>
      <div className="mt-6">
        <ApplicationsBoard />
      </div>
    </main>
  );
}
