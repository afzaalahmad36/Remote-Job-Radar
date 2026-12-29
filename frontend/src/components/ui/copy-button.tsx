"use client";

// Copies one value, when pressed and never by itself. The value is never shown or logged here.
import { useEffect, useState } from "react";

import { Icon } from "./icon";
import { button } from "./styles";

const SHOWN_MS = 2_000;

export function CopyButton({ label, value }: { label: string; value: string }) {
  const [result, setResult] = useState<"copied" | "failed" | null>(null);

  useEffect(() => {
    if (result !== "copied") return;
    const timer = setTimeout(() => setResult(null), SHOWN_MS);
    return () => clearTimeout(timer);
  }, [result]);

  const copied = result === "copied";

  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setResult("copied");
    } catch {
      setResult("failed"); // refused, or not available on this address
    }
  }

  return (
    <span className="inline-flex shrink-0 items-center gap-2">
      <button
        type="button"
        aria-label={`${copied ? "Copied" : "Copy"} ${label}`}
        // Wide enough for both words, so nothing moves under the pointer.
        className={`${button.secondary} min-w-28`}
        disabled={!value.trim()}
        onClick={copy}
      >
        <Icon name={copied ? "check" : "copy"} />
        {copied ? "Copied" : "Copy"}
      </button>
      <span role="status" className={result === "failed" ? "text-sm text-rose-800" : "sr-only"}>
        {copied && `${label} copied`}
        {result === "failed" && "Not copied: select the text instead"}
      </span>
    </span>
  );
}
