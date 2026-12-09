import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { ApplicationView } from "@/components/application-view";
import { Icon } from "@/components/ui/icon";
import { uuid } from "@/lib/params";

export const metadata: Metadata = { title: "Application · Remote Job Radar" };

export default async function ApplicationRoute({ params }: { params: Promise<{ id: string }> }) {
  const id = uuid((await params).id);
  if (!id) notFound(); // anything but an id never reaches the API
  return (
    <main className="mx-auto max-w-6xl px-4 py-8 sm:py-10">
      <Link
        className="inline-flex min-h-8 items-center gap-1.5 text-sm font-semibold text-orange-800 hover:text-orange-950"
        href="/applications"
      >
        <Icon name="chevronDown" className="size-4 rotate-90" />
        Back to the board
      </Link>
      <div className="mt-4">
        <ApplicationView key={id} id={id} />
      </div>
    </main>
  );
}
