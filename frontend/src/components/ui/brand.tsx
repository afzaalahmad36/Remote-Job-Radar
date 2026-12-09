import { Icon } from "./icon";

/** The app's mark and name, used in the top bar and above the sign-in form. */
export function Brand() {
  return (
    <span className="flex items-center gap-2.5 text-base font-bold tracking-tight text-ink">
      <span className="grid size-8 place-items-center rounded-xl bg-linear-to-br from-orange-400 to-orange-600 text-white shadow-sm">
        <Icon name="radar" />
      </span>
      Remote Job Radar
    </span>
  );
}
