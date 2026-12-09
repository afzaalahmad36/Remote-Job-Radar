// "Previous / Page 2 of 3 / Next", used by the lists. Nothing when there is only one page.
import Link from "next/link";

import { button } from "@/components/ui/styles";

interface Props {
  page: number; // from 1
  total: number; // rows in all
  size: number; // rows per page
  address: (page: number) => string;
}

export function Pager({ page, total, size, address }: Props) {
  const last = Math.max(1, Math.ceil(total / size));
  if (last === 1 && page === 1) return null;
  return (
    <nav aria-label="Pages" className="mt-8 flex items-center justify-center gap-4">
      {page > 1 && (
        <Link className={button.secondary} href={address(page - 1)}>
          Previous
        </Link>
      )}
      <span className="text-sm text-muted">
        Page {page} of {last}
      </span>
      {page < last && (
        <Link className={button.secondary} href={address(page + 1)}>
          Next
        </Link>
      )}
    </nav>
  );
}
