import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { ApplicationView } from "@/components/application-view";
import { uuid } from "@/lib/params";

export const metadata: Metadata = { title: "Application · Remote Job Radar" };

export default async function ApplicationRoute({ params }: { params: Promise<{ id: string }> }) {
  const id = uuid((await params).id);
  if (!id) notFound(); // anything but an id never reaches the API
  return (
    <main className="mx-auto max-w-2xl px-4 py-8">
      <Link className="inline-block py-1 underline" href="/applications">
        Back to the board
      </Link>
      <div className="mt-4">
        <ApplicationView key={id} id={id} />
      </div>
    </main>
  );
}
