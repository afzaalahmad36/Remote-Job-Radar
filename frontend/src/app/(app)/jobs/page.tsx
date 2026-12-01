import type { Metadata } from "next";

import { JobFilterForm, JobList } from "@/components/job-list";
import { jobsAddress, parseJobFilters } from "@/lib/jobs";
import type { SearchParams } from "@/lib/params";

export const metadata: Metadata = { title: "Jobs · Remote Job Radar" };

export default async function JobsPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const filters = parseJobFilters(await searchParams);
  const key = jobsAddress(filters);
  return (
    <main className="mx-auto max-w-2xl px-4 py-8">
      <h1 className="text-2xl font-semibold">Jobs</h1>
      <p className="mt-2 text-sm text-slate-700">
        Everything collected from your sources, newest first, whether or not it has a score.
      </p>
      <JobFilterForm key={`filters ${key}`} filters={filters} />
      <div className="mt-6">
        <JobList key={`list ${key}`} filters={filters} />
      </div>
    </main>
  );
}
