// The three states every list has besides "here it is": loading, empty and failed.
import type { ReactNode } from "react";

import { Icon, type IconName } from "./icon";
import { button, card } from "./styles";

/** Grey placeholder cards while the first answer is on its way. `label` is read out instead. */
export function CardSkeletons({ label, count = 4 }: { label: string; count?: number }) {
  return (
    <div>
      <p role="status" className="sr-only">
        {label}
      </p>
      <div aria-hidden="true" className="grid animate-pulse gap-5 md:grid-cols-2">
        {Array.from({ length: count }, (_, n) => (
          <div key={n} className={`${card} h-48 p-5`}>
            <div className="flex gap-4">
              <div className="size-12 rounded-xl bg-sand" />
              <div className="flex-1 space-y-2">
                <div className="h-4 w-2/3 rounded bg-sand" />
                <div className="h-3 w-1/3 rounded bg-sand" />
              </div>
            </div>
            <div className="mt-6 h-3 w-1/2 rounded bg-sand" />
            <div className="mt-3 h-3 w-3/4 rounded bg-sand" />
          </div>
        ))}
      </div>
    </div>
  );
}

/** A friendly box for an empty list: an icon, then what to do. */
export function EmptyBox({ icon, children }: { icon: IconName; children: ReactNode }) {
  return (
    <div className={`${card} flex flex-col items-center px-6 py-12 text-center`}>
      <span className="grid size-12 place-items-center rounded-2xl bg-orange-50 text-orange-700">
        <Icon name={icon} className="size-6" />
      </span>
      <div className="mt-4 max-w-md text-muted">{children}</div>
    </div>
  );
}

/** A request failed: the message, and a button that asks again. */
export function LoadProblem({ problem, onRetry }: { problem: string; onRetry: () => void }) {
  return (
    <>
      <p role="alert" className="rounded-2xl bg-rose-50 px-4 py-3 text-rose-800">
        {problem}
      </p>
      <button type="button" className={`${button.secondary} mt-3`} onClick={onRetry}>
        <Icon name="refresh" />
        Try again
      </button>
    </>
  );
}
