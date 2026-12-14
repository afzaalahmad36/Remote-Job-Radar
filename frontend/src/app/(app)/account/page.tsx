import type { Metadata } from "next";

import { AccountPanel } from "@/components/account-panel";
import { pageTitle } from "@/components/ui/styles";

export const metadata: Metadata = { title: "Account · Remote Job Radar" };

export default function AccountPage() {
  return (
    <main className="mx-auto max-w-2xl px-4 py-8 sm:py-10">
      <h1 className={pageTitle}>Account</h1>
      <div className="mt-6">
        <AccountPanel />
      </div>
    </main>
  );
}
