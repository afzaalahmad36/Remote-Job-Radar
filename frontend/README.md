# Web dashboard (Phases 5 and 6)

Next.js (App Router), TypeScript and Tailwind. Register, sign in, sign out, the list of ranked
matches, jobs, the applications board, sources, the CV page, your details for job forms, preferences and the account page. The browser never calls the API; the Next.js server does.

## Run it with Docker

`docker compose up --build`, from the repository root, runs it with everything else on
<http://127.0.0.1:3000>; see the root README. No Node is needed for that.

- The image ([Dockerfile](Dockerfile)) runs Next.js's standalone server as a non-root user.
- The `web` service gets only `APP_ORIGIN`, `API_INTERNAL_URL` and the two proxy settings (off by
  default), written in `docker-compose.yml`, and never the `.env` file. To publish another address, change the port and `APP_ORIGIN` together.

## Develop

Needs Node 24 (`.nvmrc`). `npm run dev` and `npm run e2e` use port 3000, so stop the container
first (`docker compose stop web`). Commands, from this folder:

```bash
npm ci                            # exact versions from the lockfile
cp .env.example .env.local
npm run dev                       # http://127.0.0.1:3000
npm run lint
npm run typecheck
npm test                          # Vitest, no network
npx playwright install chromium   # once
npm run build && npm run e2e      # Playwright against the production build
```

Open the site at exactly the address in `APP_ORIGIN` (`127.0.0.1` is not `localhost`), or signing
in is refused.

`npm run e2e` needs ports 3000, 3001 and 8765 free, and takes about a minute. Its tests:

- `smoke.spec.ts`: pages load, with no backend at all.
- `session.spec.ts`: sessions in the production build, against the stand-in `stub-api.mjs`. One
  test waits 31 seconds on purpose.
- `account.spec.ts`: the account page against the stand-in API: changing the password and deleting
  the account end the session (cookies gone), a wrong password keeps it, another origin is refused,
  and axe.
- `company-boards.spec.ts`: the forms and a company's card on a wide screen and a phone, against the
  stand-in API: no sideways scrolling, and axe.
- `phone.spec.ts`: the applications board and one application on a 375px screen, against the real
  stack: no sideways scrolling, stacked columns, controls of at least 24 by 24 pixels (WCAG 2.2 AA)
  and axe. Set `PHONE_SHOTS` to a folder to get pictures, because only a person can say how it
  looks.
- `stack.spec.ts`, `matches.spec.ts`, `profile.spec.ts`, `sources.spec.ts` and
  `applications.spec.ts`: against a real stack
  (API, worker and database). They run only when `E2E_API_URL` is set and the demo account was seeded with
  `--demo-password` (see the root README). They leave a `web-e2e-...` account behind, use only the
  invented CV of `tests/fixtures/cv`, and **delete the demo account's CV and preferences**.
  `sources.spec.ts` adds a feed at `example.com` and an invented company and deletes them again; it
  looks the feed's name up but never fetches anything.

## Look and feel

A warm theme: a cream page, white cards, warm greys and one orange accent.

- **Colours and shadows** are named once, in `@theme` in [src/app/globals.css](src/app/globals.css)
  (`canvas`, `sand`, `line`, `ink`, `muted`, `shadow-card`, `shadow-lift`); Tailwind's own palettes
  do the rest. Every text colour passes WCAG AA on white and on the cream page; `line` and `sand`
  are for borders and fills only. The axe checks in the e2e tests hold it to that.
- **Shared pieces** live in [src/components/ui/](src/components/ui/): the class lists for buttons,
  cards, fields and links (`styles.ts`), hand-drawn line icons (`icon.tsx`, hidden from screen
  readers: the text next to an icon is what is read), the brand mark, the sign-in frame, pills and
  the status colours, the score ring, the company avatar, the apply links (with "View
  original post") and the loading, empty and failed states.
- **No `style` attributes.** The security policy allows styles only with the page's nonce, so a
  `style="..."` written into the HTML would be blocked. Sizes and colours are classes; the score
  ring and the skills bar are SVG shapes whose length is an SVG attribute.
- **System fonts only** (Segoe UI on Windows, the system font elsewhere, Inter if installed):
  nothing is downloaded.
- Colour never carries meaning alone: a missing skill also says "(missing)" to a screen reader, a
  matched one has a tick, a status pill has its name, and the score ring has its number.

## The match list

- **Score:** a rank for your CV, not a probability. The warnings under it say how it was made; see
  [docs/MATCHING.md](../docs/MATCHING.md).
- **"Limited information: skills only"** marks a score the post's text played no part in (stored
  notes `no_embedding` or `not_english`). With embeddings off (`scoring.embeddings_enabled`) the
  page says so once instead of on every card. The badge only labels such scores: it does **not**
  fix the scoring defect that lets a short post reach 100.
- **Not every job is listed.** A job with nothing to compare (without an embedding model, one that
  lists no technologies) has no score, and jobs that fail your preferences are hidden unless asked.
- **Filters** (minimum score, source, jobs that fail your preferences) are kept in the address.
- **Scoring in progress:** the page checks for up to two minutes, then offers to check again.
- **Apply links** come from job posts, which anyone can write. Only plain web links and single email
  addresses are clickable (`src/lib/matches/links.ts`).
- The shape of a score's explanation is written by hand in `src/lib/matches/explain.ts`, because
  `openapi.json` only says "an object". Change it together with `app/matching/reasons.py`.

## Jobs and sources

- **Jobs** lists everything collected, with a score or not. Post text comes from the internet, so it
  is shown as plain text only. "Try again" is offered where reading a post failed; the API also
  allows it when the model step was skipped, but the list does not say which jobs those are. Salaries
  have no "per year" or "per hour" there: the endpoint does not send the period.
- **Sources** are RSS feeds and companies (Telegram is not built). The API refuses unsafe addresses, such as
  private network ones; the page words that refusal itself.
- **Add a company** (`company-form.tsx`): its jobs page on Greenhouse, Lever or Ashby, and the words
  its job titles and locations must have. Words are typed on one line with commas
  (`src/lib/board-words.ts` checks the API's limits first, so a refused form means the address).
  The card shows them; **Change words** (`board-words.tsx`) saves both lists with the address,
  because the API replaces the whole `config`. Jobs already collected stay. A company that does not
  exist shows only at the first sync, as "Last sync failed".
- **Deleting a feed or company** deletes its jobs and their scores. Tracked applications stay (see below).
  Pausing keeps everything; a paused one can still be synced by hand.
- **Sync now** only queues a sync, so the page checks for about a minute. A sync that fails the same
  way as the one before changes nothing on the source, so the page cannot tell it finished and says
  "No new result yet".

### Limits

An account may have a limited number of sources and tracked jobs, and a limited number of stored
posts (`docs/API_EXAMPLES.md`, "Limits").

- Adding a source or tracking a job past its limit is `409 quota_exceeded`. The forwarding route
  passes the API's sentence on for these two calls only (`apiMessages` in `allowlist.ts`), because
  it names the limit ("...the limit of 20 sources...") and is built from fixed words and numbers.
  Every other 409 stays a plain "conflict", which `TrackButton` reads as "already tracked": so a
  limit must never reach it as `conflict` (a test covers both).
- When a sync leaves posts out because the stored-posts limit is reached, the API puts a notice in
  the source's `last_error`. The card shows it as a notice, not as "Last sync failed", and a manual
  sync says "Synced, but some new posts were not stored". The web app finds the notice by its first
  words (`JOB_LIMIT_PREFIX`); `tests/unit/test_job_limit_notice_mirror.py` keeps them equal to the
  API's.

## Applications

- **Track** on a match or job card starts an application; a tracked card links to it.
- **"Did you apply?"** (`did-you-apply.tsx`) appears after an apply link or email was opened, on a card
  and on an application's page (after "View original post" only when a post gives no other way to
  apply). "Yes" tracks the job as Applied, or moves it there from Shortlisted (it reads the status first,
  so a job moved further in another tab is not moved back); "Not yet" saves nothing.
  `job-actions.tsx` holds the state a card's Track button shares with it.
- **Unanswered questions** (`unanswered-clicks.tsx`, `src/lib/apply-clicks.ts`): until you press "Yes" or
  "Not yet", the question is remembered in this browser (`localStorage`) and asked again above the board,
  under "Did you apply to these?". Kept: the job's id, its title and the time, for the newest 20. Signing
  out, deleting the account or signing in as someone else empties the list; a session that merely
  expires leaves it until the next sign-in. It is not shared with your other browsers. This file is the
  only one allowed to use browser storage (an ESLint rule).
- **Board** (`/applications`): a column per status, up to the 100 most recently changed. "Move to"
  changes the status; there is no drag-and-drop.
- **Reminders:** moving a job to Applied makes the API set a follow-up date a week later; any other move
  removes it. On that day the application is listed above the board under "Time to follow up"
  (`follow-ups.tsx`, its own request with `due_by`, because the board stops at 100 cards), with
  "Remind me in a week", "Done" and "Open". The application's page has the date picker
  (`follow-up-date.tsx`). "Today" is the day on the user's calendar (`src/lib/follow-up.ts`). You see
  reminders only here: nothing is emailed.
- **One application:** notes and the email draft are saved separately, each with its own button.
  Nothing is saved by itself, and leaving with unsaved text asks first (reload, closing the tab,
  links in the app, Sign out). It does **not** ask when you use the browser's Back or Forward
  buttons inside the app (the App Router offers no supported way to stop them), nor when an ended
  session sends you to sign in: the text is lost then. "Write a draft" fills the editor from the API's
  template; "Open in mail" is built from the editor's text, for one plain apply address only. A very
  long draft may not fit a mail link in every mail program: use Copy then.
- **A deleted post** (its feed was deleted) leaves the application: the card and the page say
  "Post deleted" and show the saved title, company and apply contact, without a score. Notes, draft,
  history and the status menu work as before. Adding the feed again does not re-link it, so tracking
  the same post again makes a second card.
- Nothing is ever sent by the app. Notes and drafts are personal data: kept in the page's memory
  only, never in browser storage, the address or a log.

## CV, skills and preferences

A CV and preferences are personal data. The web app keeps them only in the page's memory: never in
browser storage, the address or a log.

- **Upload:** the file's bytes are the request body, so its name is never sent. The web server reads
  it into memory with a byte count and never writes it to disk.
- **Limit:** 2 MB, set both in the API (`CV_MAX_FILE_BYTES`) and in `src/lib/server/allowlist.ts`.
  Change them together.
- **Error messages:** for a failed upload, and only then, the API's own message is shown. The API
  picks it from fixed phrases that never quote the file.
- **What is stored:** the page shows the saved text, with emails, phone numbers and links already
  hidden by the API. Names stay.
- **Replacing a CV** discards edited skills. Replacing and deleting take a second click.
- **Leaving a page** discards edits that were not saved, without asking.

## My details

`/details` holds what job forms keep asking for (name, contact, links, common answers), each field
with a **Copy** button. The same values are on an application's page under "Your details", loaded only
when that is opened. It is personal data stored as written (not masked like a CV): kept in the page's
memory only, never in browser storage, the address or a log.

- Nothing is copied without a click, and nothing is filled in or sent for the user. What was copied
  stays in the computer's clipboard, which the app cannot clear for you.
- An email draft uses the name, the links and the projects from here, nothing else.
- **Projects** (`projects-editor.tsx`, `src/lib/projects.ts`): up to 10, each a name, one or two
  sentences, skills separated by commas and an optional link, saved with the rest by the one Save
  button. "Move up" sets the order, which matters when a post lists no skills: the draft then names
  the first. A card left empty is not sent.
- `src/lib/profile.ts` lists the fields once. Its checks only let a message name the field; the API's
  checks are the ones that count.
- Leaving with unsaved changes asks first. "Delete my details" takes a second click.

## The account page

`/account` (the email in the header opens it): change the password, or delete the account. Both
need the current password again, and both end **every** session, so on success the page goes to
the sign-in page with a notice.

- **Own routes, not the allow-list:** `POST /api/account/password` and `DELETE /api/account`
  (`src/lib/server/account.ts`). They must clear the session cookies, which the allow-list's
  pass-through cannot do, and a test keeps the two API calls out of the allow-list. Same rules as
  the other routes: `Origin` must equal `APP_ORIGIN`, a small JSON body, only the named fields are
  passed on.
- **A wrong password is a 403, never a 401** (API and web agree): a 401 means "the session is
  over" to the proxy, which would sign the user out for a typo. The page shows its own words for
  `wrong_password`, `password_unchanged`, `invalid_password` and `rate_limited`, never the API's.
- **Deleting** asks for the email typed out and the password, and says what is lost, including that
  encrypted server backups keep a copy until they expire.
- Passwords exist only in the form's memory and in one request; nothing is stored or logged.

## How sign-in works

The API returns tokens in the response body. Our server routes (`src/app/api/`) put them in
httpOnly cookies, so page scripts cannot read them, and call the API for the browser.

- **Forwarding:** only calls listed in `src/lib/server/allowlist.ts`.
- **Refresh:** the API ends a session when a refresh token is used twice. So parallel requests share
  one refresh (`refresh.ts`), and its result is kept for 30 seconds for requests still on their way.
- **CSRF:** a request that changes something must have `Origin` equal to `APP_ORIGIN`.
- **Closed sign-up:** with `REGISTRATION_ENABLED=false` (the same value the API has) `/register`
  shows a plain message, the sign-in page has no sign-up link, and the register route refuses
  without calling the API. Unset or blank is open. The API refuses too, so a mismatch only costs
  a visible form that answers "closed".
- **Email links** (only when the API has email set up; no web setting): `/forgot-password`,
  `/reset-password#token=...` and `/verify#token=...`. Sign-up then shows "check your email", and a
  sign-in with an unconfirmed address offers to send the link again. The token is read from the
  fragment (which no server sees), removed from the address bar at once, kept in memory and sent
  only in a POST body. `/verify` waits for a click, because mail scanners open links. The four
  calls have their own routes (`lib/server/email-flow.ts`), not the forwarding allow-list, and
  every answer is the same for every address. `e2e/email-links.spec.ts` follows both journeys
  against the stand-in API; no real email or provider has been tried.
- **Security policy:** `src/proxy.ts` allows only scripts carrying a per-request nonce, so every
  page is rendered per request. With an https `APP_ORIGIN` it also sends
  `Strict-Transport-Security` (this host only). Its length is `HSTS_MAX_AGE_SECONDS`: unset is 300
  seconds (5 minutes), because a browser cannot be told to forget it sooner. Raise it (31536000 is
  a year, the most allowed; 0 makes browsers forget) once https has been confirmed to work. A value
  that is not a whole number in that range stops the server with a message.

Limits:

- **One server process only.** The shared refresh lives in memory. With several instances (such as
  serverless hosting), parallel requests can still sign a user out. To be solved before deployment.
- For 30 seconds, a stolen old refresh token would get the new pair without being detected.
- The API limits sign-in attempts per IP address, and all web users share the web server's, unless
  a reverse proxy is configured (`TRUSTED_PROXY_COUNT`, `PROXY_SHARED_SECRET`;
  `docs/DEPLOYMENT.md`). Then the web server passes each visitor's address on with the auth calls
  (`lib/server/visitor.ts`).
- After sign-out, an access token already issued keeps working at the API until it expires. (After
  a password change it does not: the API refuses tokens issued before the change.)

## ESLint version

ESLint 10 is used. ESLint 9 reached end of life on 2026-08-06
([version support](https://eslint.org/version-support/)).

`eslint-config-next` 16.4.6 accepts ESLint 10, but three plugins inside it (`eslint-plugin-react`,
`eslint-plugin-import`, `eslint-plugin-jsx-a11y`) do not yet list it as a supported peer. So
`npm install` prints peer warnings and `npm ls eslint` reports `invalid`; `npm ci` works. Checked
on 2026-11-27 with deliberately bad files: their rules, the React hooks and Next.js rules and our
own privacy rules all report. A Next.js issue
([#89764](https://github.com/vercel/next.js/issues/89764)) describes crashes with ESLint 10 that
did not happen here. If one does after an upgrade, pin ESLint 9 again and say why here.

## API types

`openapi.json` is exported from the FastAPI app, and `src/lib/api/schema.d.ts` is generated from
it. After changing the API, run the first command from the repository root and the second here:

```bash
uv run python -m scripts.export_openapi
npm run gen:api
```

A Python test fails if `openapi.json` is stale, and CI fails if the generated types are.
