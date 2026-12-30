"use client";

// What the two "add" forms of the Sources page share: one POST, and what went wrong with it.
import { useRouter } from "next/navigation";
import { useState } from "react";

import { callOurApi } from "@/lib/browser-api";
import { messageFor } from "@/lib/messages";
import type { Source } from "@/lib/sources";

interface NewSource {
  type: Source["type"];
  name: string;
  config: Record<string, unknown>;
}

/** `words`: how this form says "you have it already" and "the address was refused". */
export function useAddSource(words: { conflict: string; invalid_input: string }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  /** The new source, or null when it was not added (`problem` then says why). */
  async function add(source: NewSource): Promise<Source | null> {
    setBusy(true);
    setProblem("");
    const result = await callOurApi<Source>("/api/v1/sources", {
      method: "POST",
      body: JSON.stringify(source),
      contentType: "application/json",
    });
    setBusy(false);
    if (result.kind === "ok") return result.data;
    if (result.kind === "signed_out") router.replace(result.signIn);
    else if (result.code === "conflict" || result.code === "invalid_input") {
      setProblem(words[result.code]);
    } else setProblem(messageFor(result.code, result.message)); // "quota_exceeded" has the API's words
    return null;
  }

  return { add, busy, problem, setProblem };
}
