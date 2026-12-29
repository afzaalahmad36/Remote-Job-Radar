// How to apply: the post's apply link as the main button, its email beside it, then the original
// post (left out when the apply link already goes there). Only links that passed
// `safeWebLink` / `safeMailLink` are shown, and each opens in a new tab without a referrer.
import type { MouseEvent } from "react";

import { safeMailLink, safeWebLink, samePage } from "@/lib/matches/links";

import { Icon } from "./icon";
import { button } from "./styles";

const OPEN = { target: "_blank", rel: "noopener noreferrer" } as const;

interface Props {
  url: string | null;
  email: string | null;
  postUrl: string | null;
  onApply: () => void; // a way to apply was opened
}

export function ApplyLinks({ url, email, postUrl, onApply }: Props) {
  const web = safeWebLink(url);
  const mail = safeMailLink(email);
  const post = safeWebLink(postUrl);
  // The middle button opens a tab too, but is not a "click" event.
  const applying = {
    onClick: onApply,
    onAuxClick: (event: MouseEvent) => {
      if (event.button === 1) onApply();
    },
  };
  return (
    <>
      {web && (
        <a href={web.href} {...OPEN} {...applying} className={`${button.primary} break-all`}>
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
            {...applying}
            title={mail.label}
            className={`${button.secondary} px-2.5`}
          >
            <Icon name="mail" />
            <span className="sr-only">{mail.label}</span>
          </a>
        ) : (
          <a href={mail.href} {...OPEN} {...applying} className={`${button.secondary} break-all`}>
            <Icon name="mail" />
            {mail.label}
          </a>
        ))}
      {post && !(web && samePage(web.href, post.href)) && (
        // The tooltip says where it goes. With nothing else to open, the post is the way to apply.
        <a
          href={post.href}
          {...OPEN}
          {...(web || mail ? {} : applying)}
          title={new URL(post.href).hostname}
          className={button.secondary}
        >
          View original post
          <Icon name="arrowUpRight" />
        </a>
      )}
    </>
  );
}
