"use client";

// On an application's page: the saved details, each with a copy button, to fill in a job form.
// Loaded only when opened, so a phone number is not on screen each time an application is.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { CopyButton } from "@/components/ui/copy-button";
import { Chevron } from "@/components/ui/icon";
import { card, textLink, toggle } from "@/components/ui/styles";
import { callOurApi } from "@/lib/browser-api";
import { messageFor } from "@/lib/messages";
import { type Profile, savedFields } from "@/lib/profile";

export function YourDetails() {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [problem, setProblem] = useState("");

  async function load() {
    setProblem("");
    const result = await callOurApi<Profile>("/api/v1/profile");
    if (result.kind === "signed_out") router.replace(result.signIn);
    else if (result.kind === "ok") setProfile(result.data);
    else setProblem(messageFor(result.code));
  }

  function press() {
    if (!open) void load(); // each time: the details may have been edited in another tab
    setOpen(!open);
  }

  const fields = profile ? savedFields(profile) : [];
  return (
    <section aria-labelledby="details-heading" className={`${card} p-6`}>
      <h2 id="details-heading" className="text-lg font-semibold">
        Your details
      </h2>
      <p className="mt-1 text-sm text-muted">To copy into the job&apos;s form.</p>
      <button type="button" aria-expanded={open} className={`${toggle} mt-2`} onClick={press}>
        {open ? "Hide your details" : "Show your details"}
        <Chevron open={open} />
      </button>
      {open && (
        <div className="mt-3 text-sm">
          {problem ? (
            <p role="alert" className="text-rose-800">
              {problem}
            </p>
          ) : !profile ? (
            <p role="status" className="text-muted">
              Loading…
            </p>
          ) : (
            <>
              {fields.length > 0 && (
                <ul className="divide-y divide-line">
                  {fields.map(({ name, label, value }) => (
                    <li key={name} className="flex flex-wrap items-start gap-x-3 gap-y-2 py-3">
                      <div className="min-w-32 flex-1">
                        <p className="text-muted">{label}</p>
                        <p className="break-words whitespace-pre-line">{value}</p>
                      </div>
                      <CopyButton label={label} value={value} />
                    </li>
                  ))}
                </ul>
              )}
              <p className="mt-3">
                {fields.length === 0 && "Nothing saved yet. "}
                <Link className={textLink} href="/details">
                  {fields.length === 0 ? "Add your details" : "Edit your details"}
                </Link>
              </p>
            </>
          )}
        </div>
      )}
    </section>
  );
}
