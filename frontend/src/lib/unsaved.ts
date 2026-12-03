"use client";

// A warning before text that was never saved is thrown away. It asks; it never saves by itself.
//
// Covered: reload, closing the tab and leaving the site (the browser's own `beforeunload` dialog),
// links inside the app, and Sign out (which calls `confirmLeave`).
// NOT covered: the browser's Back and Forward buttons within the app, because the App Router offers
// no supported way to stop them, and being sent to sign-in when the session has ended.
import { useEffect } from "react";

export const LEAVE_QUESTION = "Your notes or draft are not saved. Leave and lose the changes?";

const unsaved = new Set<symbol>(); // one entry per editor that holds unsaved text

/** True if it is fine to leave: nothing is unsaved, or the user agrees to lose it. */
export function confirmLeave(): boolean {
  return unsaved.size === 0 || window.confirm(LEAVE_QUESTION);
}

function onBeforeUnload(event: BeforeUnloadEvent) {
  event.preventDefault(); // the browser shows its own wording
  event.returnValue = true; // for browsers that still look here
}

/** Whether this click would take the user to another page of the app. */
function leavesThisPage(event: MouseEvent): boolean {
  if (event.defaultPrevented || event.button !== 0) return false;
  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return false; // elsewhere
  const link = event.target instanceof Element ? event.target.closest("a[href]") : null;
  if (!(link instanceof HTMLAnchorElement)) return false;
  if ((link.target && link.target !== "_self") || link.hasAttribute("download")) return false;
  const to = new URL(link.href, window.location.href);
  // Another site is a real page load, which `beforeunload` covers; `mailto:` leaves nothing.
  if (to.origin !== window.location.origin) return false;
  return to.pathname !== window.location.pathname || to.search !== window.location.search;
}

function onClick(event: MouseEvent) {
  if (!leavesThisPage(event) || confirmLeave()) return;
  event.preventDefault();
  event.stopPropagation(); // so the link's own handler never navigates
}

/** Warn before leaving while `isUnsaved`. Any number of editors may use it at once. */
export function useLeaveWarning(isUnsaved: boolean): void {
  useEffect(() => {
    if (!isUnsaved) return;
    const editor = Symbol();
    unsaved.add(editor);
    // Adding the same function twice does nothing, so every editor may add it. On `window`, in the
    // capture phase, this runs before React hands the click to the link.
    window.addEventListener("beforeunload", onBeforeUnload);
    window.addEventListener("click", onClick, true);
    return () => {
      unsaved.delete(editor);
      if (unsaved.size > 0) return;
      window.removeEventListener("beforeunload", onBeforeUnload);
      window.removeEventListener("click", onClick, true);
    };
  }, [isUnsaved]);
}
