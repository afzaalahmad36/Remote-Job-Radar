import Link from "next/link";
import { connection } from "next/server";

import { Brand } from "@/components/ui/brand";
import { button } from "@/components/ui/styles";

// Our own 404 page: the built-in one is made at build time, so its scripts carry no nonce and the
// security policy would block them. `connection()` waits for a real request before rendering.
export default async function NotFound() {
  await connection();
  return (
    <main className="mx-auto max-w-md px-4 py-20 text-center">
      <div className="flex justify-center">
        <Brand />
      </div>
      <p className="mt-10 text-6xl font-bold tracking-tight text-orange-700">404</p>
      <h1 className="mt-3 text-2xl font-bold tracking-tight">Page not found</h1>
      <p className="mt-2 text-muted">This address does not lead anywhere on the radar.</p>
      <p className="mt-8">
        <Link className={button.primary} href="/">
          Back to the dashboard
        </Link>
      </p>
    </main>
  );
}
