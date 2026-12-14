// Shared class lists, so a button or a card looks the same on every page. Plain strings: a
// component adds its own spacing after them (`${button.primary} w-full`).

const BUTTON =
  "inline-flex min-h-9 items-center justify-center gap-2 rounded-full px-4 py-1.5 text-sm font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-60";

export const button = {
  /** The one main action of a page or a card. Orange 700: white text on it passes AA. */
  primary: `${BUTTON} bg-orange-700 text-white shadow-sm hover:bg-orange-800`,
  /** Everything else that is a button. */
  secondary: `${BUTTON} border border-line bg-white text-ink hover:bg-sand`,
  /** What cannot be undone, such as deleting the account. Rose 700: white text on it passes AA. */
  danger: `${BUTTON} bg-rose-700 text-white shadow-sm hover:bg-rose-800`,
  /** A button that should not draw the eye, such as "Sign out". */
  quiet: `${BUTTON} text-muted hover:bg-sand hover:text-ink`,
} as const;

/** A white card on the cream page. */
export const card = "rounded-2xl border border-line bg-white shadow-card";

/** A job card in a grid: it rises a little under the pointer. */
export const liftCard = `${card} flex h-full flex-col p-5 transition hover:-translate-y-0.5 hover:shadow-lift`;

/** A text input, select or textarea. */
export const field =
  "mt-1 block w-full rounded-xl border border-line bg-white px-3 py-2 text-ink shadow-xs transition-colors hover:border-orange-200 focus:border-orange-500";

/** A link inside running text: underlined, so it is not told apart by colour alone. */
export const textLink =
  "font-medium text-orange-800 underline decoration-orange-300 underline-offset-2 hover:decoration-orange-700";

/** A small text button that opens or closes something below it ("Why this score?"). */
export const toggle =
  "inline-flex min-h-8 items-center gap-1 self-start text-sm font-semibold text-orange-800 hover:text-orange-950";

/** The heading at the top of a page. */
export const pageTitle = "text-3xl font-bold tracking-tight text-ink";
