// "Previous / Page 2 of 3 / Next", used by the lists. Nothing when there is only one page.
import Link from "next/link";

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
    <nav aria-label="Pages" className="mt-6 flex items-center gap-4">
      {page > 1 && (
        <Link className="underline" href={address(page - 1)}>
          Previous
        </Link>
      )}
      <span>
        Page {page} of {last}
      </span>
      {page < last && (
        <Link className="underline" href={address(page + 1)}>
          Next
        </Link>
      )}
    </nav>
  );
}
