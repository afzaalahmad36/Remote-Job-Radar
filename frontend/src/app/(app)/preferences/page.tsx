import type { Metadata } from "next";

import { PreferencesForm } from "@/components/preferences-form";

export const metadata: Metadata = { title: "Preferences · Remote Job Radar" };

export default function PreferencesPage() {
  return (
    <main className="mx-auto max-w-2xl px-4 py-8">
      <h1 className="text-2xl font-semibold">Preferences</h1>
      <p className="mt-2 text-sm text-slate-700">
        A job that clearly fails one of these gets a low score and is hidden unless you ask. A post
        that does not say is not held against it.
      </p>
      <div className="mt-6">
        <PreferencesForm />
      </div>
    </main>
  );
}
