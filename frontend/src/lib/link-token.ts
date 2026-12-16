"use client";

import { useEffect, useState } from "react";

/**
 * The token of an emailed link, from the `#token=...` part of the address. That part never reaches
 * a server, and it is removed from the address bar (and so from the history) as soon as it is read:
 * the token then lives only in this page's memory.
 *
 * `undefined` while not yet read, null if the link holds none.
 */
export function useLinkToken(): string | null | undefined {
  const [token, setToken] = useState<string | null>();
  useEffect(() => {
    function take() {
      const found = new URLSearchParams(window.location.hash.slice(1)).get("token");
      if (found !== null) window.history.replaceState(null, "", window.location.pathname);
      // Keeps a token already read: the effect can run again with the address already clean.
      setToken((current) => found || (current ?? null));
    }
    take();
    window.addEventListener("hashchange", take); // another link opened in this same tab
    return () => window.removeEventListener("hashchange", take);
  }, []);
  return token;
}
