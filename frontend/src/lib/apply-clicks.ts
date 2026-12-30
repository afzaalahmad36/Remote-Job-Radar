// The jobs whose apply link was opened, until the user says whether they applied. Kept in this
// browser only (localStorage), never sent: the job's id, its title and the time, under the id of
// the account they belong to. Signing out empties it, and so does another account signing in.

const KEY = "job-radar:apply-clicks";
export const MAX_CLICKS = 20; // the newest ones

export interface ApplyClick {
  kind: "job" | "application"; // an application only when its post was deleted
  id: string;
  title: string;
  at: string; // ISO time
}

interface Stored {
  owner: string | null;
  clicks: ApplyClick[];
}

function isClick(value: unknown): value is ApplyClick {
  if (typeof value !== "object" || value === null) return false;
  const click = value as Record<string, unknown>;
  return (
    (click.kind === "job" || click.kind === "application") &&
    typeof click.id === "string" &&
    typeof click.title === "string" &&
    typeof click.at === "string"
  );
}

// Storage can be blocked or full, and anything may have been written there. This list is a
// convenience, so every failure means "nothing remembered", never a broken page.
function read(): Stored {
  try {
    const found = JSON.parse(localStorage.getItem(KEY) ?? "null") as Partial<Stored> | null;
    return {
      owner: typeof found?.owner === "string" ? found.owner : null,
      clicks: Array.isArray(found?.clicks) ? found.clicks.filter(isClick) : [],
    };
  } catch {
    return { owner: null, clicks: [] };
  }
}

function write(stored: Stored): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(stored));
  } catch {
    // not remembered
  }
}

/** Newest first. */
export const applyClicks = (): ApplyClick[] => read().clicks;

/** Called once the signed-in user is known: another account's list is dropped. */
export function claimApplyClicks(owner: string): void {
  if (read().owner !== owner) write({ owner, clicks: [] });
}

/** A job that is on the list already keeps its first time. */
export function rememberApplyClick(click: Omit<ApplyClick, "at">, now = new Date()): void {
  const { owner, clicks } = read();
  if (clicks.some((c) => c.id === click.id)) return;
  write({ owner, clicks: [{ ...click, at: now.toISOString() }, ...clicks].slice(0, MAX_CLICKS) });
}

export function forgetApplyClicks(ids: readonly string[]): void {
  const { owner, clicks } = read();
  const left = clicks.filter((c) => !ids.includes(c.id));
  if (left.length < clicks.length) write({ owner, clicks: left });
}

export function clearApplyClicks(): void {
  try {
    localStorage.removeItem(KEY);
  } catch {
    // storage is blocked, so nothing was kept either
  }
}
