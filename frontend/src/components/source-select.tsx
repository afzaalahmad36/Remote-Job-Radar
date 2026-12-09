"use client";

// A choice of one of the user's feeds, inside a filter form.
import { useEffect, useState } from "react";

import { field } from "@/components/ui/styles";
import type { components } from "@/lib/api/schema";
import { callOurApi } from "@/lib/browser-api";

type SourcePage = components["schemas"]["Page_SourceRead_"];

export function SourceSelect({ defaultValue }: { defaultValue?: string }) {
  const [sources, setSources] = useState<SourcePage["items"]>([]);

  useEffect(() => {
    const controller = new AbortController();
    callOurApi<SourcePage>("/api/v1/sources?limit=100", { signal: controller.signal })
      .then((result) => {
        // On a failure the list beside this one reports the problem; nothing to add here.
        if (!controller.signal.aborted && result.kind === "ok") setSources(result.data.items);
      })
      .catch(() => undefined); // only an abort throws
    return () => controller.abort();
  }, []);

  // Until the feeds are known, a chosen one is still sent with the form.
  const chosenIsListed = sources.some((source) => source.id === defaultValue);
  return (
    <label className="block text-sm font-medium">
      Source
      <select
        // A new key once the feeds arrive, so that `defaultValue` applies to them.
        key={sources.length}
        name="source"
        defaultValue={defaultValue ?? ""}
        className={`${field} max-w-56`}
      >
        <option value="">All sources</option>
        {defaultValue && !chosenIsListed && <option value={defaultValue}>Chosen source</option>}
        {sources.map((source) => (
          <option key={source.id} value={source.id}>
            {source.name}
          </option>
        ))}
      </select>
    </label>
  );
}
