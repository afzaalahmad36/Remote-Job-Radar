// How to apply: the post's link as the main button, its email beside it. Only links that passed
// `safeWebLink` / `safeMailLink` are shown, and each opens in a new tab without a referrer.
import { safeMailLink, safeWebLink } from "@/lib/matches/links";

import { Icon } from "./icon";
import { button } from "./styles";

const OPEN = { target: "_blank", rel: "noopener noreferrer" } as const;

export function ApplyLinks({ url, email }: { url: string | null; email: string | null }) {
  const web = safeWebLink(url);
  const mail = safeMailLink(email);
  return (
    <>
      {web && (
        <a href={web.href} {...OPEN} className={`${button.primary} break-all`}>
          {web.label}
          <Icon name="arrowUpRight" />
        </a>
      )}
      {mail &&
        (web ? (
          // Next to the main button only the envelope shows; the address is its name and tooltip.
          <a
            href={mail.href}
            {...OPEN}
            title={mail.label}
            className={`${button.secondary} px-2.5`}
          >
            <Icon name="mail" />
            <span className="sr-only">{mail.label}</span>
          </a>
        ) : (
          <a href={mail.href} {...OPEN} className={`${button.secondary} break-all`}>
            <Icon name="mail" />
            {mail.label}
          </a>
        ))}
    </>
  );
}
