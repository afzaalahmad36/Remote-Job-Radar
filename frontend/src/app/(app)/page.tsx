// "(app)" is a route group: it shares a layout but adds nothing to the address, so this is "/".
import { MatchFilters } from "@/components/match-filters";
import { MatchList } from "@/components/match-list";
import { pageTitle } from "@/components/ui/styles";
import { filtersAddress, parseFilters } from "@/lib/matches/filters";

export default async function MatchesPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const filters = parseFilters(await searchParams);
  // A new key for new filters: both components start afresh with them.
  const key = filtersAddress(filters);
  return (
    <main className="mx-auto max-w-6xl px-4 py-8 sm:py-10">
      <h1 className={pageTitle}>Your matches</h1>
      <p className="mt-2 text-muted">
        The score ranks jobs against your CV. It is not a probability of getting the job.
      </p>
      <div className="mt-6">
        <MatchFilters key={`filters ${key}`} filters={filters} />
      </div>
      <div className="mt-6">
        <MatchList key={`list ${key}`} filters={filters} />
      </div>
    </main>
  );
}
