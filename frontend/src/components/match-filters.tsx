"use client";

import { useRouter } from "next/navigation";
import type { FormEvent } from "react";

import { SourceSelect } from "@/components/source-select";
import { button, card, field } from "@/components/ui/styles";
import { type Filters, filtersAddress, parseFilters } from "@/lib/matches/filters";

/** Applying puts the filters into the address; the page then reads them from there. */
export function MatchFilters({ filters }: { filters: Filters }) {
  const router = useRouter();

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const next = parseFilters({
      min: String(form.get("min") ?? ""),
      all: form.get("all") ? "1" : undefined,
      source: String(form.get("source") ?? ""),
    });
    router.push(filtersAddress(next)); // back on page 1
  }

  return (
    <form onSubmit={apply} className={`${card} flex flex-wrap items-end gap-4 p-4`}>
      <label className="block text-sm font-medium">
        Minimum score
        <input
          type="number"
          name="min"
          min={0}
          max={100}
          step={1}
          defaultValue={filters.min ?? ""}
          className={`${field} w-28`}
        />
      </label>
      <label className="flex min-h-10 items-center gap-2 text-sm">
        <input
          type="checkbox"
          name="all"
          defaultChecked={filters.all}
          className="size-4 accent-orange-700"
        />
        Show jobs that fail my filters
      </label>
      <SourceSelect defaultValue={filters.source} />
      <button type="submit" className={`${button.primary} ml-auto min-h-10`}>
        Apply
      </button>
    </form>
  );
}
