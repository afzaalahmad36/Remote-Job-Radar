// The list's filters live in the address (`/?min=60&all=1&page=2`), so reload and back work.
import { pageNumber, type SearchParams, uuid, whole } from "@/lib/params";

export const PAGE_SIZE = 20;

export interface Filters {
  min: number | null; // minimum score
  all: boolean; // also show jobs that fail a hard filter
  source?: string; // only this feed's jobs
  page: number; // from 1
}

export function parseFilters(params: SearchParams): Filters {
  return {
    min: whole(params.min, 0, 100),
    all: params.all === "1",
    source: uuid(params.source),
    page: pageNumber(params.page),
  };
}

/** The page address for these filters. Defaults are left out. */
export function filtersAddress({ min, all, source, page }: Filters): string {
  const query = new URLSearchParams();
  if (min !== null) query.set("min", String(min));
  if (all) query.set("all", "1");
  if (source) query.set("source", source);
  if (page > 1) query.set("page", String(page));
  const text = query.toString();
  return text ? `/?${text}` : "/";
}

/** The same filters in the words of `GET /matches`. */
export function matchesPath({ min, all, source, page }: Filters): `/api/v1/${string}` {
  const query = new URLSearchParams({
    limit: String(PAGE_SIZE),
    offset: String((page - 1) * PAGE_SIZE),
  });
  if (min !== null) query.set("min_score", String(min));
  if (all) query.set("include_filtered", "true");
  if (source) query.set("source_id", source);
  return `/api/v1/matches?${query}`;
}
