import type { Metadata } from "next";

import { JobFilterForm, JobList } from "@/components/job-list";
import { pageTitle } from "@/components/ui/styles";
import { jobsAddress, parseJobFilters } from "@/lib/jobs";
import type { SearchParams } from "@/lib/params";

export const metadata: Metadata = { title: "Jobs · Remote Job Radar" };

export default async function JobsPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const filters = parseJobFilters(await searchParams);
  const key = jobsAddress(filters);
  return (
    <main className="mx-auto max-w-6xl px-4 py-8 sm:py-10">
      <h1 className={pageTitle}>Jobs</h1>
      <p className="mt-2 text-muted">
        Everything collected from your sources, newest first, whether or not it has a score.
      </p>
      <div className="mt-6">
        <JobFilterForm key={`filters ${key}`} filters={filters} />
      </div>
      <div className="mt-6">
        <JobList key={`list ${key}`} filters={filters} />
      </div>
    </main>
  );
}
