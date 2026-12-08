import type { ReactNode } from "react";

import { Brand } from "./brand";
import { card } from "./styles";

/** The frame of the signed-out pages: the brand, then one card with a title, a line and the form. */
export function AuthShell({
  title,
  intro,
  children,
}: {
  title: string;
  intro: string;
  children: ReactNode;
}) {
  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center px-4 py-12">
      <div className="mb-8 flex justify-center">
        <Brand />
      </div>
      <div className={`${card} p-8`}>
        <h1 className="text-2xl font-bold tracking-tight">{title}</h1>
        <p className="mt-1.5 text-muted">{intro}</p>
        {children}
      </div>
    </main>
  );
}
