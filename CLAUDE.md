# CLAUDE.md — Remote Job Radar

## 1. Project overview

**Remote Job Radar** is an AI-powered job pipeline. It:

1. Ingests job posts from Telegram channels, RSS feeds and job boards.
2. Uses an LLM to extract structured data (title, stack, salary, remote policy, apply email/URL).
3. Scores each job against the user's CV (0-100) with written reasons.
4. Drafts a tailored application email and tracks status: `new → shortlisted → applied → replied → interview → offer / rejected`.

**Purpose:** portfolio project. Code must be clean, tested, typed and explainable in an interview. The owner must understand every line, so prefer simple and readable over clever.

**Owner context:** MERN/Next.js developer, intermediate in Python. Explain Python-specific idioms briefly when introducing them (async, Pydantic, SQLAlchemy sessions, dependency injection).

---

## 2. Tech stack

| Layer | Choice |
|---|---|
| Language | Python 3.12 |
| API | FastAPI (async) + Uvicorn |
| Validation/settings | Pydantic v2 + pydantic-settings |
| Database | PostgreSQL 16 + pgvector |
| ORM / migrations | SQLAlchemy 2.0 (async, typed `Mapped[]`) + Alembic |
| Background jobs | Celery + Redis (beat for schedules) |
| Telegram ingest | Telethon (deferred, see section 14) |
| RSS ingest | feedparser + httpx |
| Company boards | Greenhouse, Lever, Ashby public JSON listings with httpx, no key |
| Extraction | Deterministic rules first (`app/extraction/`), then an optional LLM for what the rules miss |
| LLM | Provider-agnostic client over each provider's REST API with httpx, no vendor SDK: Gemini (free tier) now, a local Ollama later. JSON output validated by Pydantic. No paid API key is used anywhere |
| Embeddings | Configurable provider behind an interface; stored in pgvector |
| Auth | JWT (access + refresh), password hashing with argon2 |
| Frontend | Next.js + TypeScript + Tailwind (in `/frontend`) |
| Testing | pytest, pytest-asyncio, httpx `AsyncClient`, a real Postgres test database |
| Quality | ruff (lint + format), mypy (strict on `app/`), pre-commit |
| DevOps | Docker, Docker Compose, GitHub Actions |
| Deploy | One Linux server: `docker-compose.prod.yml` with Caddy for https (not deployed yet; see `docs/PRODUCTION_SERVER.md`) |
| Package manager | `uv` (use `pyproject.toml`, no `requirements.txt`) |

---

## 3. Repository layout

```
job-radar/
├── CLAUDE.md
├── README.md
├── pyproject.toml
├── docker-compose.yml
├── docker-compose.demo.yml     # overlay: a second copy of the stack for a tunnel demo (docs/DEMO_TUNNEL.md)
├── docker-compose.prod.yml     # standalone stack for one Linux server with Caddy; NOT deployed (docs/PRODUCTION_SERVER.md)
├── .github/                    # workflows/ (ci, security, image-scan, codeql), dependabot.yml, audit-ignore.txt
├── .trivyignore.yaml           # findings the image scan accepts (each with a reason and an expiry); empty
│   ├── email/                  # Mailer interface, EmailMessage, SMTP and console adapters, factory, templates (the text of every email)
├── .env.prod.example           # placeholders for it; the real .env.prod is git-ignored
├── deploy/                     # caddy/Caddyfile, postgres/ (roles.sql, grants.sql, init/10-roles.sh), backup.sh (age, public keys only), restore.sh, health-check.sh
├── Dockerfile
├── .env.example
├── .env.demo.example           # placeholders for the demo stack; the real .env.demo is git-ignored
├── alembic.ini
├── migrations/                 # Alembic versions
├── app/
│   ├── main.py                 # FastAPI app factory, router registration
│   ├── core/
│   │   ├── config.py           # Settings (pydantic-settings)
│   │   ├── security.py         # JWT, password hashing
│   │   ├── logging.py          # structured logging setup
│   │   └── exceptions.py       # domain exceptions + handlers
│   ├── db/
│   │   ├── base.py             # Declarative base
│   │   ├── session.py          # async engine + session dependency
│   │   ├── engine_options.py   # connect/statement/idle time limits for every engine (API and task profiles)
│   ├── models/                 # SQLAlchemy models (one file per entity)
│   ├── schemas/                # Pydantic request/response/LLM-output schemas
│   ├── routers/                # Thin HTTP layer only
│   ├── services/               # Business logic (no FastAPI imports)
│   ├── repositories/           # DB queries (optional; keep services clean)
│   ├── ingestion/
│   │   ├── base.py             # Source interface
│   │   ├── telegram.py         # not built yet (deferred, section 14)
│   │   ├── download.py         # one safe GET for every source: SSRF check per hop, time and size limits, sanitized errors
│   │   ├── board_address.py    # a company's jobs page -> the site and the company's name; pure
│   │   ├── company_board.py    # Greenhouse/Lever/Ashby listings -> posts, with the user's title/location words
│   │   └── rss.py
│   ├── extraction/
│   │   ├── rules.py            # deterministic extraction (regex/keywords/dictionary), no I/O
│   │   ├── contacts.py         # email/phone finding and masking (bounded scans, no slow regexes)
│   │   ├── salary.py           # salary amounts, currency and period
│   │   ├── stack.py            # technology dictionary
│   │   ├── seniority.py        # seniority words (shared by the job rules and the CV suggestions)
│   │   ├── types.py            # Found / Confidence
│   │   ├── merge.py            # rules + model result: the model never beats a HIGH rule value
│   │   ├── schema.py           # JobExtraction: the contract for LLM output
│   │   ├── plan.py             # rules-phase decision: state, enrichment, fixed error phrases (pure)
│   │   ├── text_hash.py        # post text normalization + raw_text_hash (one place)
│   │   └── limits.py           # time limits of one extraction run, chosen together
│   ├── cv/                     # CV handling (personal data): imports no LLM client and no HTTP library (a test checks it)
│   │   ├── text.py             # clean + mask CV text (emails, phones, links); pure, bounded regexes
│   │   ├── pdf_worker.py       # standalone script: reads ONE PDF from stdin in its own process; imports only pypdf
│   │   ├── pdf_text.py         # runs the worker with a hard timeout and kills it; page/char caps; fixed failure codes
│   │   ├── skills.py           # CV skills: the stack dictionary scan without the job-post caps; cleans the user's edited list
│   │   └── suggestions.py      # years of experience and seniority guesses, each with its kind of match; shown, never scored
│   ├── drafts/
│   │   └── email.py            # the application email as a pure template: facts in, subject/body/mailto out; no LLM, no I/O
│   ├── llm/
│   │   ├── base.py             # provider-neutral types, errors, the LLMClient interface
│   │   ├── client.py           # build_client + the privacy/size/logging guard; the only door
│   │   ├── providers/          # one adapter per provider (gemini, fake); client.py imports them
│   │   └── prompts.py          # Prompt templates (versioned)
│   ├── matching/
│   │   ├── embeddings.py       # what is embedded (job text, CV chunks), hashes, vector checks, the Embedder interface; pure
│   │   ├── fake_embedder.py    # deterministic 384-dim vectors for tests and dev (refused in production)
│   │   ├── fastembed_embedder.py # the ONLY module that imports fastembed/onnxruntime; loads the pinned weights from /models, offline
│   │   ├── factory.py          # build_embedder(settings): imports the real embedder only when asked for
│   │   ├── scoring.py          # the 0-100 score: skill coverage, hard filters, embedding similarity, weights, cap; pure, no LLM, never sees CV text
│   │   ├── reasons.py          # MatchReasons: the Pydantic contract of job_matches.reasons (extra=forbid), NOTE_MESSAGES
│   │   └── inputs_hash.py      # match_inputs_hash: the identity of everything one score read
│   ├── tasks/                  # Celery tasks (thin wrappers around services) + Redis helpers
│   │   ├── celery_app.py       # config, the two queues (celery, embed) and the beat schedule
│   │   ├── account_mail.py     # send_token_email, send_already_registered_email (one UUID argument each), purge_expired_email_tokens
│   │   ├── heartbeat.py        # beat_heartbeat: the Redis key that proves beat and a worker are alive
│   │   ├── common.py           # session factory for a task, ENQUEUE_ERRORS, RETRYABLE_ERRORS (no LLM import)
│   │   ├── embedding.py        # embed_job, embed_cv, sweep_embeddings; imports no LLM client and no HTTP library (a test checks it)
│   │   ├── matching.py         # score_user_matches, sweep_matches, publishing with a dedup key, the re-score requests the other tasks make; main queue, loads no model, imports no LLM client
│   │   └── jobs.py
│   └── api_deps.py             # shared FastAPI dependencies
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── conftest.py
│   └── *_helpers.py, fakes.py  # shared setup and test doubles
├── scripts/                    # manual CLI helpers: try_extraction, eval_label, eval_*, recompute_extractions, calibrate_similarity, eval_match_sheet / eval_match_label / eval_match_score (the matching evaluation, docs/MATCHING.md section 10), seed_demo (never run by CI or app code; the web-e2e CI job does run seed_demo), create_user (makes or deletes one account by hand when sign-up is closed: random password printed once, refuses `ENV=production` without `--allow-production`, writes only to a database named `jobradar`), export_openapi (writes frontend/openapi.json; a test fails if it is stale), plus check_no_cv_files (rejects CV files and database dumps; run by pre-commit and by a test) db_guard (the one place a script opens a database engine), send_test_email (sends ONE fixed test email to check the SMTP settings; asks first, never prints the password) and audit_ignore (reads `.github/audit-ignore.txt` for the security workflow; standard library only)
└── frontend/                   # Next.js app (Phase 6: sign-in, matches, jobs, sources, CV, skills, preferences and the account page (change password, delete account: own routes under src/app/api/account, because they clear the cookies); Phase 5: the applications board; its own Dockerfile and the Compose service `web`; see frontend/README.md). src/lib/matches/explain.ts mirrors app/matching/reasons.py by hand. The browser never calls the API: src/lib/server/ holds tokens, refresh and the forwarding allow-list
```

---

## 4. Architecture rules

- **Layering:** `routers → services → repositories/models`. Dependencies point inward only.
  - Routers: parse request, call a service, return a schema. No business logic, no raw queries.
  - Services: business logic. **Must not import FastAPI.** Receive the DB session as an argument.
  - Models: persistence only. Schemas: API/LLM contracts only. Never return ORM models directly from endpoints.
- **Async everywhere** in the API path. Never call blocking I/O (requests, sync DB drivers, `time.sleep`) inside `async def`. Use `httpx.AsyncClient`, async SQLAlchemy, `asyncio.sleep`.
- **Celery tasks are thin:** they call a service function. Tasks must be **idempotent** (safe to retry) and deduplicate by `source + external_id`.
- **Outbound requests to user-supplied URLs must pass `app/core/url_safety.py` (SSRF protection) immediately before every request and every redirect hop.** Checking only when the URL is saved is not enough: DNS and redirects can change later.
- **LLM calls go through `app/llm/client.py` only.** Provider adapters (`app/llm/providers/`) are imported by `client.py` and nowhere else, and no vendor SDK is used (a test checks both). Rules come first: the LLM is asked only for what `app/extraction/rules.py` could not find.
- **LLM output is untrusted.** Always parse into a Pydantic schema; on validation failure retry once with the error message (field names only, never the received values), then give up on the LLM for that job and keep the rules' result (built: `services/enrichment_service.py`). A link or a salary from a model is accepted only if it appears in the post (built: `merge.merge`). Never `eval` or trust raw text.
- **Request IDs** (`app/core/request_id.py`): every response has `X-Request-ID`, made by the API
  (one sent by a client is ignored), and every log line written while the request is handled,
  Uvicorn's access and error lines included, has `request_id`. Task lines have none.
- **Email** (`app/email/`, `services/email_delivery.py`, `tasks/email_cap.py`; settings `EMAIL_PROVIDER`
  `none` (default) | `smtp` | `console`, `EMAIL_FROM`, `PUBLIC_APP_URL`, `SMTP_*`, `EMAIL_DAILY_CAP`): a
  `Mailer` interface (`base.py`) with an SMTP adapter on the standard library (`smtplib` in a worker
  thread, no dependency; TLS is verified, `starttls` that the server does not offer **fails**
  instead of falling back; the message is pure 7-bit on the wire) and a development `console`
  adapter (refused in production: its log would hold working links). `EmailMessage` is ONE plain
  address, a one-line subject and a body, validated on construction (no header injection), and its
  `repr` hides address and body. A failure is only a `FailureKind` (`transient`, `rejected`,
  `config`), never the server's words (they repeat the address). `templates.py` holds all the text:
  fixed wording, links built from `PUBLIC_APP_URL` (never a request's Host header) with the token
  in the `#fragment`, so no server, log or Referer ever sees it. `deliver()` counts BEFORE sending
  (a failed send counts, so a retry loop hits the cap), drops over `EMAIL_DAILY_CAP` with one warning
  a day, and sends anyway when the Redis counter is down (a reset must not wait on a counter). Nothing
  logs an address, a link or an SMTP reply. `EMAIL_PROVIDER=none` sends nothing. Check a setup by
  hand with `scripts/send_test_email.py`. The prod compose sets `PUBLIC_APP_URL` from the same
  expression as the web server's `APP_ORIGIN`.
- **Account recovery** (`services/account_recovery_service.py`, `email_token_service.py`,
  `account_mail_service.py`, `core/email_token_codec.py`, `tasks/account_mail.py`; routes in
  `routers/auth.py`; settings `EMAIL_REQUEST_LIMIT_ATTEMPTS` 3 / `_WINDOW_SECONDS` 3600).
  `settings.email_enabled` (provider not `none`) switches it on. **Off (the default): nothing
  changes**: `POST /auth/register` is the 201 it was and the account is confirmed at once,
  sign-in has no gate, `forgot-password` is 503 `email_unavailable`, `resend-verification` is a
  202 that sends nothing. **On:** `register` answers **202** `{"status": "check_your_email"}`, the
  same for a new address and a taken one (new: an unconfirmed account and a confirmation link;
  taken: a notice with no token; the password is hashed on both paths so the time is alike);
  `POST /auth/verify {token}` and `POST /auth/reset-password {token, new_password}` are 204 or a
  400 `invalid_token` that is the same for every reason a token can be wrong; `resend-verification`
  and `forgot-password` are always 202; an unconfirmed account with the right password gets **403**
  `email_not_verified` at `login` (after the password check, so it cannot be probed; not an
  `AuthenticationError`, so the failed-sign-in limiter does not count it; 403 and not 401 for the
  web proxy's sake). A token is `<row id>.<128-bit HMAC>` over purpose, id and user id, with a key
  derived from `SECRET_KEY` under its own label: the `email_tokens` row has NO token material, the
  broker carries only the row's id (a UUID), and the worker rebuilds the token to put in the email.
  Redeeming locks the row (`FOR UPDATE`) and sets `used_at` in the same transaction as what the
  token allows, so a failure leaves the link usable and two clicks cannot both win. Lifetimes are
  constants: verify 24 h, reset 1 h (`email/templates.py`, the numbers the email text states).
  Issuing a new token of a purpose stops the older open ones; a reset stops all of them, ends
  every session (`account_service.set_password`, shared with the password change) and confirms the
  address. Every request that names an address first counts against a per-address limit
  (`api_deps.get_email_request_limit`, key `mail-to:<HMAC of the email>`, shared by sign-up,
  resend and forgot): 429 `rate_limited`, the same whether or not the address has an account.
  **Same answer, not the same speed** for resend and forgot (a known address costs one more
  write); documented, not hidden. The worker tasks (`send_token_email`, `send_already_registered_email`,
  one UUID argument each; transient failures retry 3 times) end their transaction before the SMTP
  conversation; the daily purge `purge_expired_email_tokens` (beat, 03:27 UTC) deletes tokens
  expired over a day. A queue that is down is logged without an address and the request still
  answers 202 (resend and forgot are the retry). The web app
  has the pages: `/forgot-password`, `/reset-password#token=`, `/verify#token=`, "check your email"
  after sign-up and "send it again" on a refused sign-in. They need no web setting. The token is
  read from the fragment, removed from the address at once and sent only in a POST body; `/verify`
  waits for a click, so a mail scanner that opens the link uses up nothing. The four calls have
  their own web routes (`lib/server/email-flow.ts`), not the forwarding allow-list. **Deploy the
  web app before setting `EMAIL_PROVIDER`: an older one expects sign-up to answer 201.**
- **Supply chain** (`.github/`, `docs/SECURITY.md`): `security.yml` runs `pip-audit` (pinned,
  `--require-hashes --strict`, on `uv export --locked --no-dev`) and `npm audit --audit-level=high`
  on a pull request that changes a lockfile and every Monday; it is **not a required check** (a
  workflow skipped by `paths` never reports). `.github/audit-ignore.txt` lists accepted advisories
  as `ID | reason | review by DATE`: a line without a reason, or past its date, fails the audit
  (`scripts/audit_ignore.py`, stdlib only). The default is to FIX (`uv lock --upgrade-package`).
  Dependabot (`dependabot.yml`) opens grouped weekly updates and must not touch the Node image
  (equals `frontend/.nvmrc`) or the Python image's minor version (equals `.python-version`).
  Every GitHub Action is pinned to a full commit SHA with its version in a comment; for an
  annotated tag use the peeled `^{}` commit, not the tag object (a test checks the format).
  Workflows may only read the repository. Dependabot alerts, secret scanning and branch
  protection are repository settings, listed in `docs/SECURITY.md`. **Image scan**
  (`image-scan.yml`, Trivy through its pinned action): builds both images as CI does; the CHECKS fail
  on a fixable CRITICAL vulnerability and on any HIGH or CRITICAL secret, never on an unfixed
  finding (the Debian bases carry dozens, red for good otherwise); the REPORT of all HIGH and
  CRITICAL goes to the Security tab as SARIF, off pull requests only. `.trivyignore.yaml` accepts a
  finding with `statement` and `expired_at` (Trivy stops honouring it after that date; a test
  refuses an entry without either). Both Dockerfiles run `apt-get upgrade` in the final stage (the
  Node image is pinned exactly, so its packages would stay old) and the web runtime has no npm,
  npx, corepack or yarn (nothing runs them; they held 33 findings): the OS layer is therefore not
  bit-for-bit reproducible. **CodeQL** (`codeql.yml`, python and javascript-typescript, no build,
  default queries) reports to the Security tab and never fails the workflow; code scanning's
  "default setup" must stay off. Only the two scanning jobs may hold `security-events: write`
  (a test). Not scanned: the third-party images the production stack pulls.
- **Quotas** (`app/core/quotas.py`, `services/quota_service.py`; settings `MAX_SOURCES_PER_USER` 20,
  `MAX_APPLICATIONS_PER_USER` 1,000, `MAX_JOBS_PER_USER` 5,000, `WRITE_RATE_LIMIT_ATTEMPTS` /
  `_WINDOW_SECONDS` 60 / 60): `POST /sources` and `POST /applications` past the limit are **409
  `quota_exceeded`** with `quota` and `limit` in the body. The count and the insert are one step,
  under `FOR NO KEY UPDATE` on the user's row (not `FOR UPDATE`, which would block the foreign-key
  checks of other inserts), so concurrent requests cannot both pass (tested with real
  transactions). A paused source counts. Ingestion stores a user's posts up to the job limit: posts
  already stored use no room, the newest of the new ones that fit are kept, the rest are left out
  and the source's `last_error` carries `JOB_LIMIT_NOTICE` (the sync still counts as a success);
  two of one user's sources fetched at the same moment may pass the limit by up to a feed's worth.
  Nothing is ever deleted to make room, and lowering a limit deletes nothing. The web app shows the
  API's own sentence for `quota_exceeded` on the two calls that can hit one (`apiMessages`), never
  as "conflict" (which the Track button reads as "already tracked"), and shows `JOB_LIMIT_NOTICE`
  on a source as a notice, found by its first words (a test keeps the two sides equal). Services take a
  `Quotas` whose defaults equal the settings' defaults, so forgetting to pass it is safe, not
  unlimited. Every POST/PUT/PATCH/DELETE has a rate limit; a test reads the routers and fails for
  a new write without one (it must also find at least 20 routes: FastAPI keeps included routes
  private, and an earlier version of the guard checked nothing). Retention (deleting old posts)
  is not built: it needs a rule about posts still in a feed's window.
- **Account self-service** (`routers/users.py`, `services/account_service.py`): `POST
  /users/me/password` `{current_password, new_password}` and `DELETE /users/me` `{password}`, both
  204 and both needing the current password again. A change stores the new hash, revokes **every**
  refresh-token family of the user and sets `users.password_changed_at`; `get_current_user` refuses
  an access token whose `iat` is before it (both in whole seconds, so one issued in the same second
  before the change is still accepted: a window under a second, pinned by a test). Deletion is one
  `DELETE FROM users`: every table with a user column cascades (a test reads the schema and fails
  if one does not); encrypted backups keep the account until `BACKUP_KEEP_DAYS`. A wrong password is
  `WrongPasswordError`: **403** `wrong_password` (not 401, because the web proxy treats any 401 as an
  ended session), an `AuthenticationError` subclass so the failed-sign-in limiter below counts it
  (same bucket as sign-in: 429 once used up). The new password may not equal the current one (422
  `password_unchanged`, checked after the password so it cannot be probed). Passwords and emails
  are never logged: a deletion logs the user id only. Known limit: deleting an account also deletes
  its `llm_usage` rows, so a throwaway account could reset the daily request cap it used.
- **Visitor's address** (`core/client_address.py`, `frontend/src/lib/server/visitor.ts`): the
  per-address auth limit uses the connection's address, unless the caller sends `X-Proxy-Secret`
  equal to `PROXY_SHARED_SECRET` with an IP in `X-Client-IP`. The web server sends both with the
  auth calls only, when `TRUSTED_PROXY_COUNT` (web, default 0) is set, taking that entry from the
  end of `X-Forwarded-For`. Off by default. A wrong secret is silently ignored.
- **Failed sign-ins per account** (`api_deps.get_sign_in_limit`): 30 in 15 minutes from any
  address, beside the per-address limit; then 429, the right password included. Only wrong
  credentials stay counted, an unknown email like a real one, and the key is an HMAC of the email.
  Accepted cost: whoever knows an email can block its sign-in for the window (open sessions and
  refresh are unaffected).
- **Rate limits** (sign-in per client address; sync, extraction retry, re-score and CV upload per
  user): sliding windows counted in Redis (`tasks/rate_limits.py`), so all API processes share
  them; a refused attempt is not counted. If Redis cannot answer (1 s deadline), the process counts
  in its own memory instead (`core/rate_limit.py::enforce`): never locked out, never unlimited, but
  weaker while it lasts. Redis is then left alone for 10 s, and the outage is logged once.
- **Failing sweeps** (`app/tasks/sweep_watch.py`): each of the three sweep tasks counts failed
  runs in a row in Redis. The third writes one ERROR line (`Sweep <name> has failed 3 times in a
  row (<type>)`), repeated every 12 more (about hourly), and a good run after that says it works
  again. Not noticed: a sweep that never runs, or a run killed by the hard time limit.
- **Database time limits** (`app/db/engine_options.py`, constants, not settings): every engine
  the API and the tasks open sets a connect timeout, a server-side `statement_timeout`, an
  `idle_in_transaction_session_timeout` and (API only) a pool wait. API: 5 s connect, 15 s
  statement, 30 s idle in transaction, 5 s pool. Tasks: 10 s, 60 s (the Celery soft limit), 120 s.
  Migrations set none (a schema change can be long). A database that cannot answer (down, pool
  empty, query cancelled, transaction ended for idling) is a 503 `database_unavailable` with
  `Retry-After: 5` (`core/exceptions.py::handle_database_failure`); any other database error and
  any `OSError` with no driver frame in its traceback stay a 500. Consequence for new code: **do
  not hold a transaction open across slow work** (a request body, a subprocess, a network call);
  commit first, as `PUT /cv` does before it reads the body.
- **Database roles** (production stack only, `deploy/postgres/`): `postgres` (superuser, reachable
  only through the db container's own socket: `pg_hba.conf` rejects it over the network),
  `jobradar_owner` (owns the schema; used only by the one-shot `migrate` service through
  `MIGRATION_DATABASE_URL`) and `jobradar_app` (what api, worker, worker-embed and beat connect as:
  rows only, no DDL, no `COPY PROGRAM`, no access to `alembic_version`, `jobradar` database only).
  Created once, when the data folder is new, by `init/10-roles.sh` (`roles.sql` + `grants.sql`, one
  source of truth that `tests/integration/test_database_roles.py` also runs). `grants.sql` is
  idempotent and `deploy/restore.sh` re-applies it, because grants belong to one database.
  `migrations/env.py` takes `sqlalchemy.url`, else `MIGRATION_DATABASE_URL`, else `DATABASE_URL`
  (`Settings.schema_database_url`), and revokes `alembic_version` from `jobradar_app` when that
  role exists. `env_file` would give every container every secret, so the compose file empties
  `DB_PASSWORD`, `OWNER_DB_PASSWORD` and `APP_DB_PASSWORD` in each. Local Compose, the demo stack
  and CI still use the superuser (they are not exposed and the tests need DDL). **A new migration
  that needs a superuser (an extension) must be run by hand as `postgres`.**
- **Background liveness** (`app/tasks/heartbeat.py`): beat sends `beat_heartbeat` every 60 s, a
  main-queue worker runs it and writes the Redis key `heartbeat:beat` with a 5-minute expiry, so the
  key exists only while beat AND a worker are alive. It is not part of `/health/ready` (a stalled
  worker must not make the API look down). `deploy/health-check.sh` reads it, checks the health of
  `api`, `worker`, `worker-embed` and `web`, and that some active source was synced (or created)
  within two ingest intervals, and lists every problem in one `UNHEALTHY` line plus the `/fail` ping.
- **Health:** `GET /api/v1/health` is liveness and asks nothing else. `GET /api/v1/health/ready`
  (`services/readiness.py`, `tasks/readiness.py`) is readiness: the database (`SELECT 1`) and
  Redis (one PING, no retries) side by side, 2 s each; 200 or 503 `not_ready`, and `checks` holds
  only `ok` / `unavailable` (never a reason; the log gets the exception type). No login.
- **API docs** (`app/main.py`): `/docs`, `/redoc` and `/openapi.json` are served only when
  `ENV` is not `production`; there they answer 404. `create_app(...).openapi()` still works in
  code, so `scripts/export_openapi` is unaffected. The web app has no page, route or file with
  those names and its allow-list cannot forward them (`frontend/src/api-docs-hidden.test.ts`).
- **Config via environment only** (`app/core/config.py`). No hard-coded secrets, URLs or model names.
  With `ENV=production` the app refuses to start with a weak `SECRET_KEY`, an example database
  password, a wildcard or non-https CORS origin, a fake provider, or no choice for
  `REGISTRATION_ENABLED`.
- **Registration** (`REGISTRATION_ENABLED`, `api_deps.require_registration_open`): unset or blank
  is open (local use); production refuses to start until it is `true` or `false`. When `false`,
  `POST /auth/register` answers 403 `registration_closed` before the body is validated or the
  database is touched, so the answer is identical for a new email and a taken one and for a
  malformed body. Sign-in is unaffected. The web app reads the same variable (docker-compose
  passes it): `/register` then shows a plain message and the sign-in page drops its link; the
  API stays the real gate.
- **Dependency injection** via FastAPI `Depends` (session, current user, settings) to keep code testable.

---

## 5. Data model (core entities)

| Table | Key fields |
|---|---|
| `users` | id, email (stored lowercase, unique), hashed_password (argon2id), password_changed_at (NULL until the first change: an access token issued before it is refused), email_verified_at (NULL: the address was never confirmed; set by a confirmation or reset link, or at creation when no link can be sent (email off, `create_user`, the demo); the migration set it for every account that existed; sign-in needs it only while email is on), created_at, updated_at |
| `refresh_tokens` | id, user_id, family_id, token_hash (SHA-256, unique), expires_at, revoked_at, created_at. One `family_id` per login; each refresh revokes the used token and issues a new one in the same family; replaying a used token revokes the whole family |
| `email_tokens` | id, user_id (FK users, ON DELETE CASCADE), purpose (enum `email_token_purpose`: `verify`, `reset`), created_at, expires_at, used_at. **No token material:** the link is `<id>.<HMAC>` made from `SECRET_KEY` (see "Account recovery" in section 4). Indexed on (user_id, purpose) and expires_at. A used or replaced token has `used_at` set; a daily task deletes rows expired over a day. |
| `cvs` | id, user_id (FK users, ON DELETE CASCADE, **unique**: one CV per user, uploading again replaces it), text (the CV as text, after emails, phones and links were masked; the uploaded file is never stored), source_format (enum `pdf`/`text`), page_count (PDFs), char_count, content_hash (SHA-256 of `text`), skills (array, at most 100 names of at most 50 characters; read from the text on upload, then editable), skills_edited (false while the list is the extractor's, true once the user saved their own; a new upload resets both), created_at, updated_at. Built. embedding `vector(384)` with embedding_model, embedding_text_hash and embedded_at (the same four columns as `jobs`; see "Embeddings"). Built. Personal data: never sent to a hosted provider, never logged, a custom `__repr__` hides the text. `DELETE /cv` deletes the row. |
| `sources` | id, user_id (FK users, ON DELETE CASCADE, indexed), type (`telegram`/`rss`/`company_board`), name, config (JSONB; RSS requires `url`; a company board `url` plus optional `title_words` and `location_words`; unknown keys rejected), is_active, last_synced_at (last successful sync), etag + last_modified (conditional-GET validators), last_error (short, sanitized reason the last sync failed; NULL after a success). A user only ever sees their own sources (others' are 404, never 403). A user cannot have two RSS sources with the same normalized URL (lowercase host, no default port, trailing slash or fragment): 409 `duplicate_source`, checked in the service, not by a DB constraint; nor two boards of the same company on the same site. Prefer `is_active=false` over deleting: deleting a source cascades to its jobs |
| `jobs` | id, source_id (a job belongs to a user through its source; `GET /jobs` joins `sources.user_id`), external_id (the post's GUID, else its link, else `sha256:` of title+link+date), raw_text (plain text, never HTML), post_url (the post's own web page, from the feed's link; NULL when there is none we would keep: http/https only, no user name, at most 2,000 characters; never fetched by us, not the apply link, not used by extraction or scoring; the migration filled old rows from an `external_id` that is a web address), title, company, stack (array), seniority (enum), salary_min/max/currency, salary_period (enum `year/month/week/day/hour`; NULL when the post gives amounts without a period), remote_policy, apply_email, apply_url, posted_at, created_at, the embedding (see "Embeddings" below: embedding `vector(384)`, embedding_model, embedding_text_hash, embedded_at), and the extraction state (see "Extraction state" below): extraction_status, llm_enrichment, extraction_method, extraction_rules_version, extraction_prompt_version, extraction_model (NULL when rules only), extracted_at, extraction_error (sanitized, max 500), extraction_attempts, extraction_retries, raw_text_hash. **Unique:** (source_id, external_id). **Check:** `extraction_status <> 'extracted' OR title IS NOT NULL` |
| `job_preferences` | id, user_id (FK users, ON DELETE CASCADE, **unique**), seniority_levels (`seniority[]`), remote_policies (`remote_policy[]`; an empty array means no preference), min_salary + salary_currency (ISO code) + salary_period (all three or none: a check constraint), notes (free text, masked like a CV), created_at, updated_at. Written only when the user saves (`PUT /preferences`); reading before the first save creates no row. Personal data like the CV: never logged, never sent to a provider, a custom `__repr__` hides the notes. |
| `application_profiles` | id, user_id (FK users, ON DELETE CASCADE, **unique**), full_name, email (to give employers; not the sign-in address), phone, location, linkedin_url, github_url, portfolio_url, introduction (at most 2,000 characters), notice_period, salary_expectation, work_permit (all nullable free text), projects (JSONB list, `[]` by default, check at most 10: each `{name, description, skills, url}`, name 100 and description 300 characters, 20 skills in the CV's spelling; validated by `ProjectWrite`), created_at, updated_at. What job forms ask for, kept to be copied (`GET`/`PUT`/`DELETE /api/v1/profile`; `PUT` replaces everything except `projects`, which stay when the request leaves them out (`[]` deletes them), reading before the first save creates no row, `DELETE` is a 204 also when empty). **Stored as written, not masked**: personal data in its plainest form. Never logged (the code imports no `logging`), never sent to a provider or scored; only `services/profile_service.py` reads all of it, and `services/draft_service.py` the name, the three links and the projects for an email draft (tests list every file that names it and the columns a draft may read); a custom `__repr__` hides it; `backup.sh --exclude-cv-data` leaves its rows out; a 422 never repeats a value. Web: `/details` and the "Your details" panel on an application's page (`profile-form.tsx` with `projects-editor.tsx`, `your-details.tsx`, loaded only when opened; the panel does not list projects). |
| `llm_usage` | id, user_id (FK users, ON DELETE CASCADE), job_id (FK jobs, ON DELETE SET NULL, indexed), provider, model, prompt_version, outcome (short text code, see below), input_tokens / output_tokens / thought_tokens (nullable), created_at. One row per provider request, no post or response text. Indexed on (user_id, created_at) and created_at, for the daily and per-minute caps. Written by `services/llm_budget.py` (called by the enrichment service, which the `extract_job` task runs; rows appear only when a model may be asked). `outcome` values: `reserved` (the request is about to be made, or the worker died before filling in the result), `abandoned` (a `reserved` row the sweep gave up on; still counts), `ok`, `rate_limited` (429), `unavailable` (5xx), `timeout`, `invalid_response` (the reply was empty or failed validation), `rejected` (the provider refused the request with a 4xx status). Every outcome counts toward the caps except a deleted row (a request that never left) |
| `job_matches` | id, user_id (FK users, ON DELETE CASCADE), job_id (FK jobs, ON DELETE CASCADE, indexed), score (`SMALLINT`, check 0-100), filters_failed (a hard filter failed: the score is capped and lists hide the row by default), missing_skills (`varchar(100)[]`, check at most 30), reasons (JSONB, the explanation, validated by `MatchReasons`), scorer_version, inputs_hash (SHA-256 of everything the score read), created_at, updated_at. **Unique:** (user_id, job_id). Indexed on (user_id, score) and job_id. Built (Phase 4, PR 4), see "Job scoring". |
| `match_status` | user_id (PK, FK users, ON DELETE CASCADE), requested_seq + finished_seq (bigint counters: pending is `requested_seq > finished_seq`), requested_at, finished_at, running_since (cleared when a run ends; older than 5 minutes means the run died), queued_at (when the sweep last queued the user), fingerprint (scorer version + settings of the last finished run), failure_count (failed runs in a row, at most 3 before the sweep stops), last_error (a fixed code), last_candidates, last_written, created_at, updated_at. Counters, timestamps and codes only: no CV text, skills or notes. Built (Phase 4, PR 5). |
| `applications` | id, user_id (FK users, ON DELETE CASCADE), job_id (FK jobs, **ON DELETE SET NULL**, nullable, indexed), job_title + job_company + job_apply_url + job_apply_email + job_source_name + job_post_url (the copy of the job that outlives it, written only by `services/application_snapshot.py`: when tracking starts, on every change to the application and just before its feed is deleted; check: a row without a job has a `job_source_name`; the apply email is a third party's address), status (enum `application_status`: shortlisted, applied, replied, interview, offer, rejected; no `new`, a job with no row is new), notes (at most 5,000 characters), email_draft (at most 10,000), follow_up_on (DATE, NULL for no reminder), created_at, updated_at. **Unique:** (user_id, job_id). Indexed on (user_id, status). Personal data: a custom `__repr__` hides the text. Built (Phase 5, PR 1), see "Applications". |
| `application_events` | id, application_id (FK applications, ON DELETE CASCADE), from_status (NULL when tracking started), to_status, created_at (`clock_timestamp()`). The audit trail, written in the same transaction as the change; rows are only added. Indexed on (application_id, created_at). Built (Phase 5, PR 1). |

Conventions: UUID primary keys, `created_at`/`updated_at` timestamps (UTC, timezone-aware), enums as Postgres enums, indexes on all foreign keys and on `jobs.created_at`, `job_matches.score`.

### Extraction state

**Built:** the columns, enums, indexes and the check constraint above, `RULES_VERSION` and `app/extraction/text_hash.py` (the one place the post text is normalized: trim and collapse whitespace, no case folding); and the whole extraction flow (steps 1 to 5 below): `app/extraction/plan.py` (pure decisions, the fixed `ExtractionError` phrases), `app/repositories/extraction_repository.py` (compare-and-set SQL, hash-reuse lookup), `app/services/extraction_service.py` (`extract_job(factory, job_id, ...)`, the rules phase), `app/services/enrichment_service.py` (the model path), `app/services/llm_budget.py` (caps, throttle, reservation rows), `app/services/cooldown.py` with its Redis implementation `app/tasks/cooldown.py`, and stack grounding in `app/extraction/merge.py`. It is run by the Celery task `extract_job` (`app/tasks/jobs.py`), queued by the post-ingest hook, the sweep and the retry endpoint (below). With the kill switch off (the default) the task still runs the rules; it only never asks a model.

Why `extract_job` takes a session *factory* and not a session: a run is several short transactions (read, write the rules' result, and later reserve, call the provider, write the answer), and none may stay open while a provider request is in flight. Each phase function (`load_snapshot`, `find_reusable`, `write_*`) does take a session.

`extraction_status`:

| Value | Meaning |
|---|---|
| `pending` | Not processed yet, or the rules found no title and the model may still be asked. "Rules phase not run" is `extraction_method IS NULL`, not this status. |
| `extracted` | A title exists (the check constraint enforces it). The job is usable. |
| `extraction_failed` | No title and no further attempt will happen on its own. `extraction_error` has a short sanitized reason. A retry can revive it. Set at once when no title was found and no enrichment can happen (provider `none` or kill switch off). |
| `not_a_job` | The model said `is_job_posting=false`. Rules cannot tell, so only enrichment sets it. Rules data is kept. `GET /jobs` does **not** filter it out. |

`llm_enrichment`: `not_needed` (default; both key fields found by the rules), `pending` (a key field is missing and the post passes `LLM_MIN_POST_CHARS`; waits for provider, quota and kill switch), `done` (valid model answer merged, or an identical text reused), `skipped` (post under the gate, given up after `LLM_ENRICHMENT_GIVE_UP_DAYS`, or the reply failed validation twice; the reason goes in `extraction_error`; rules data is kept).

Transitions, per `extract_job(job_id)` run (all built):
1. Rules phase (built): runs only for a job that is `pending` / `not_needed`; a job already `pending` for the model is left for step 3, anything else is a no-op (`already_done`). It writes the rules' result at once with `extraction_method=rules`, the versions, `extracted_at` and `extraction_attempts + 1`, overwriting every extraction field (so a revived job loses its old model result). Title found: `extracted`. No title: stays `pending` while a model could still be asked, otherwise `extraction_failed` straight away with a fixed reason. `extraction_attempts` counts rules-phase runs and doubles as the version for step 5.
2. Enrichment decision (built): both key fields found: `not_needed`; a key field missing and the post under the gate: `skipped` (`post too short for the model`); a model client exists, or a title is already there: `pending`; no title and no client: `skipped` plus `extraction_failed` (`no title found; the model is not enabled`). Before that, a job with the same `raw_text_hash` is copied instead if it is finished (`extraction_method` set, `llm_enrichment` `done` or `not_needed`, status `extracted` or `not_a_job`) and was made by the current rules version and, if a model was used, the current prompt version; a model-enriched donor is preferred. Only extraction fields are copied, never ids, source, text or ownership. If the rules phase itself raises, the job is stored as `extraction_failed` / `skipped` (`unexpected error`) instead of raising, so a sweep cannot loop on it; the error log line holds only the job id and the exception type, never the message or a traceback (both can quote the post).
3. Model call (built, `enrichment_service.enrich_job`), only for a job that is `pending` and only when a client and a cooldown store are both given (the kill switch decides whether `build_client` returns a client at all): a valid answer is merged (`extraction_method=rules_llm`, model and prompt version set, `done`); `is_job_posting=false` gives `not_a_job`; an answer with no title anywhere gives `extraction_failed` (`no title found`). A 429, a 5xx, a timeout, a full cap or throttle, or a pause in effect changes nothing on the job (it stays `pending`; the result is `deferred` with a reason and a retry hint of at least one second). An invalid answer (or an empty or cut-off one) is retried once with field names only, then the model is given up on (`skipped`, `model reply was not valid`): at most 2 requests per run. A request refused by our own guard gives `skipped` (`request refused locally`). A request the provider refuses with a 4xx is told apart by its status (`LLMRejected.status_code`, a number, never provider text): only a **400**, which is about that job's content, gives `skipped` (`model request was rejected`, no pause, a warning log). Every other refusal (401 bad key, 403 no access, 404 unknown model, any other 4xx, or an error with no status) is a **configuration failure**, not the job's fault: the job stays `pending`, the result is `deferred` (`configuration`, retry hint 900 s), everyone pauses for 15 minutes (the longest pause we allow), and an error-level log line (job id and status only) makes it visible. The request is still counted (`rejected`). Just before spending a request the service looks once more for a finished job with identical text and copies it instead. A model-supplied stack entry is kept only if it appears in the post (case-insensitive, whole word, also by its dictionary spelling); dropped entries are counted in a log line (`field=stack count=N`, nothing else). `salary_period` stays NULL when the rules found amounts without a period: the model's period is never mixed into the rules' amounts (the salary is taken whole from one side). The model's salary group replaces a low-confidence rules guess only if the post supports **all** of it: every amount it gives (min and max) must literally appear in the post as a number (commas, dots or spaces as thousands separators; a `k` suffix means thousands, so `90k` supports 90,000 and a bare `90` does not), and a period it gives must be stated in the post in words a salary uses (per year, annually, /mo, weekly, per day, hourly, ...). Otherwise the whole group is rejected, not trimmed, and the rules' value stays.
   Reservation (built, `llm_budget.reserve`): before a request, one short transaction takes a global advisory lock, counts the user's and all `llm_usage` rows in the last 24 hours and all rows in the last minute, and inserts a row with outcome `reserved` if all three are under their limits; the provider call then runs with no transaction open, and a second short transaction fills in the outcome and tokens (for a valid answer, in the same transaction as the job's result). A worker that dies after reserving leaves a `reserved` row that keeps counting inside the 24 h window (the provider may have counted the request); `abandon_stale_reservations` (built; the extraction sweep calls it) relabels rows older than 10 minutes `abandoned`, which also count, and logs a warning when more than 3 abandoned rows fall in one 24 h window, so a crash loop is visible. A request that never left (refused by the privacy or size guard: `LLMError.never_sent`) has its row deleted. Every other failed request keeps its row. The limits are `LLM_DAILY_REQUEST_CAP_PER_USER` and `LLM_DAILY_REQUEST_CAP_GLOBAL` (rolling 24 h) and `LLM_REQUESTS_PER_MINUTE` (rolling 60 s, over all users); a window is `created_at > now - window`, so a row exactly 24 h or 60 s old no longer counts. A refusal says which limit is full and when enough rows age out for a place to open. The defaults (100 per user and 150 overall per day, 5 per minute) are deliberately below the 500 per day and 15 per minute seen for gemini-3.5-flash-lite on the free tier, and there are no validation ceilings: limits depend on the model and the project.
   Cooldown (built: the `Cooldown` Protocol in `services/cooldown.py`, `RedisCooldown` in `tasks/cooldown.py`, `FakeCooldown` in tests): a shared Redis key `llm:cooldown:<provider>` with an expiry, started after a 429 (the `Retry-After` kept between 30 s and 900 s, 60 s without one), after a 5xx, timeout or dropped connection (30 s) and after a rejected request (900 s); a longer pause is never shortened. If Redis is unreachable or slow the check **fails closed**: no model request is made and the job stays as it is, while the rules phase keeps working because it needs no Redis. Every deferral carries a retry hint of at least one second and the "store is down" one at least 60 s, so a caller that honours the hint cannot tight-loop while Redis is down; the sweep makes one pass per scheduled run and has no retry loop inside it.
4. Sweep (built: `services/extraction_sweep.py` for the database steps, `sweep_extraction` in `tasks/jobs.py` for queueing; beat runs it every 5 minutes, a constant `SWEEP_INTERVAL_SECONDS`, not a setting). In order: (1) `abandon_stale_reservations`; (2) give-up: one set-based UPDATE of every job still `pending` after `LLM_ENRICHMENT_GIVE_UP_DAYS` (counted from `extracted_at`, the moment the rules phase made it wait, falling back to `created_at` only when `extracted_at` is NULL; so a row that sat in the database before the pipeline ran still gets the full period, and a retried job gets a fresh one when its new rules phase runs) to `skipped` with `gave up waiting for the model`, and `extraction_status` becomes `extraction_failed` where the job has no title (the rules' data stays); (3) queue up to 100 jobs with `extraction_method IS NULL` that are `pending` / `not_needed` (new jobs whose task was lost, and jobs a retry reset), oldest first; (4) queue jobs waiting for the model, oldest first, **only when asking could succeed**: a client exists (provider set and kill switch on), no pause is in effect, and the global budget has room, in which case at most as many jobs as there are global places left; owners who used their daily cap are left out so they cannot fill the batch and starve others. With the default provider `none`, step 4 queues nothing. The database steps (1 and 2) need no Redis and always run. If the queue is unreachable the sweep logs one warning at the first failed publish and stops queueing for that run (no loop, no retry inside the sweep: the next scheduled sweep is the retry); if the cooldown store is unreachable it logs one warning and skips step 4 only.
5. Every state change is a compare-and-set (built: all four `write_*` functions of `repositories/extraction_repository.py`, used by the rules phase, hash reuse and the model path; the sweep's give-up and the retry reset are conditional UPDATEs of their own): `UPDATE jobs SET ... WHERE id = :id AND extraction_status = :seen AND llm_enrichment = :seen AND extraction_attempts = :seen`, with `extraction_attempts + 1` in the rules write. Zero rows means another worker got there first: the run logs it, writes nothing more and returns `lost_race`; the winner's result stands. Tested with two real transactions racing on one job (exactly one writes). Nothing is locked while a worker works; the per-job Redis lock only saves duplicate provider requests, and these writes are what keep the data correct.

Retry endpoint `POST /api/v1/jobs/{id}/extract` (built): owner only (others get the same 404 as a missing job), rate-limited per user in its own bucket (the `SYNC_RATE_LIMIT_*` numbers, separate from the sync bucket). Allowed when the job is `extraction_failed` or its `llm_enrichment` is `skipped`, otherwise 409 `not_retryable`. At most 5 retries per job, then 409 `retries_exhausted`. The count is `extraction_retries`, a separate column from `extraction_attempts`: attempts also grow with sweeps and Celery redeliveries, so using it would let the system's own re-runs use up the user's retries. A retry sets `extraction_status=pending`, `llm_enrichment=not_needed`, `extraction_method=NULL` and clears `extraction_error`, adds one to `extraction_retries`, enqueues the task and returns 202 (`queued`, or `already_running` without using a retry when a run holds the job's lock). The reset and the enqueue happen in one transaction that is committed only after the task was queued (with a 2 s delay so the commit lands first; if a worker is ever early, the sweep finds the job because `extraction_method` is NULL), so if the queue is unreachable the reset is rolled back, no retry is used and the answer is 503 `queue_unavailable`. Clearing `extraction_method` keeps "rules phase not run" true for the sweep, so a lost message cannot strand the job. **The retry endpoint is the only code that sets `extraction_method` back to NULL.** It does not bypass the length gate, the budgets or the kill switch.

Migration note: `jobs.seniority` was free text that nothing wrote to. The migration fails loudly if any row has a value, then converts the column to the `seniority` enum. Postgres cannot remove an enum value, so a downgrade leaves `not_a_job` in the `extraction_status` type (rows holding it move to `extraction_failed`).

---

## 6. Core pipelines

**Ingestion → Extraction → Matching**
1. `ingest_source` (`services/ingestion_service.py`) fetches a source through its `SourceFetcher` (`ingestion/`: RSS now, Telegram later) → stores only `raw_text`, `posted_at` (UTC), `external_id`, `post_url` and `extraction_status=pending` in `jobs`; the structured fields stay NULL until step 2. Idempotent: `INSERT … ON CONFLICT (source_id, external_id) DO NOTHING` (rows inserted in a fixed order), so re-runs and overlapping syncs insert nothing twice. Network I/O never runs inside an open DB transaction: fetch first, then write. `raw_text` is capped at 20,000 characters per post. Changing a source's config URL clears its etag, last_modified and last_error. A failing source never raises: a short sanitized message goes to `sources.last_error` (no IPs, internal hostnames or stack traces) and the other sources are unaffected. RSS fetching: we fetch with httpx and feedparser only parses the bytes (always via a file-like object, never a str/bytes path or URL); `url_safety` runs before the first request and before every redirect hop (redirects are followed manually, max 3); timeouts 5 s connect / 10 s read / 20 s overall; body capped at 2 MB (decoded) and 200 entries; conditional GET via ETag / Last-Modified. It runs in the background as Celery tasks (`app/tasks/`, thin wrappers around the services; Redis broker, JSON only, no result backend, `acks_late`, soft 60 s / hard 90 s limits, prefetch 1): `ingest_source(source_id)` (re-loads the source, skips it if deleted, own NullPool engine per run because each task has its own event loop), `ingest_all_active_sources()` (beat, every `INGEST_INTERVAL_MINUTES`: one task per active source, spread over a few seconds), and `purge_expired_refresh_tokens()` (beat, daily: only tokens expired more than 7 days ago, so a rotated-but-unexpired token is always kept for reuse detection) and `purge_expired_email_tokens()` (beat, daily: tokens expired more than a day ago). Two runs of one source never overlap: a Redis lock with an expiry (token-owned, 120 s TTL) per source; a run that finds it held is skipped, not queued. `POST /sources/{id}/sync` (owner only, rate-limited per user) just enqueues the task and returns 202 (`queued`, or `already_running` if a sync is in progress); the result appears in `sources.last_synced_at` / `last_error` and `GET /jobs`. Every post a sync actually inserts is then queued for extraction by the ingest task (`IngestionSummary.new_job_ids`, the ids `INSERT ... RETURNING` returned, spread over a few seconds); a failed publish is only logged and never fails the sync, because the extraction sweep is the safety net. The Celery task `extract_job(job_id)` (soft 60 s / hard 90 s from `limits.py`, retrying only database and Redis errors and never a provider outcome, which the service decides) takes a per-job Redis lock (token-owned, 120 s TTL; an optimisation against double requests, the compare-and-set writes stay the correctness guarantee), builds the real client (`build_client`) and the Redis cooldown inside the task, and uses its own `NullPool` engine like the ingest task.
2. **Extraction (Phase 3).** Built: the deterministic rules (`app/extraction/rules.py`: emails, links, salary and period, remote policy, seniority, stack, title, company), pure functions with no I/O that never raise and run in milliseconds even on hostile 20,000-character input (a timed test enforces it); the `JobExtraction` schema; `merge.merge`; the `extract_job_v1` prompt; the provider-agnostic client with its privacy guard and the Gemini adapter; and the time limits (`app/extraction/limits.py`). The key fields (`merge.KEY_FIELDS`) are a title and a stack; LOW-confidence guesses count as missing; the apply contact, company, remote policy, salary and seniority are optional and never trigger a request (measured on two real feeds: a model cannot supply an apply link that the post's text does not contain). `merge.merge` combines the rules' result with the model's, and a model never overrides a HIGH-confidence rule value. A post shorter than `LLM_MIN_POST_CHARS` (default 500, `merge.is_too_short_to_enrich`) is never sent: it is a headline-only stub and stays rules-only (measured: stubs were 172-268 characters, real posts at least 1,945). `extract_job(job_id)` (built) runs the rules first and writes that result at once, so a job is usable as soon as a title is found; only if a key field is still missing is the model asked, through `app/llm/client.py`, for the remaining fields. Enrichment is a separate, optional state that waits for the provider, quotas and the kill switch, and is given up after `LLM_ENRICHMENT_GIVE_UP_DAYS` with the rules' data kept (built: the sweep). Each run makes at most 2 provider requests and has an overall deadline (`limits.py`; Celery soft 60 s / hard 90 s; the per-job lock outlives the hard limit), enforced by the service and the task. The rules' output is heuristic: expect misses and the occasional wrong guess, which is why a confidence is kept per field. `rules_v2` (`RULES_VERSION`) added general rules found by diagnosing the first accuracy run: a post naming more than 12 distinct technologies reports no stack (a recruiter's list); a technology only named in a customer list or an "X alternative" phrase, and an ambiguous English word (swift, rust, ruby, ...) written in lower case, are not stack; money in a benefit sentence (401(k) match, stipend, allowance, bonus) with no pay word is not a salary, and `$` with `CAN`/`CAD` in the sentence is CAD; a title loses a leading "FULL TIME:" and a trailing parenthetical holding a price, "welcome", WFH or training (seniority is read from the cleaned title); `WFH` is remote unless its line makes it an option, a policy or a few days a week, and links are ignored when reading the remote policy. `rules_v3` added one board-specific rule, written from a diagnosis of all 200 stored posts: when the text itself gives mixed remote signals (a remote word next to a hybrid or on-site word, which `_remote_policy` leaves undecided) and the post's `Headquarters:` header (first 6 non-empty lines) names remote, anywhere or worldwide with no hybrid, on-site or in-office word in that line, the policy is remote (HIGH); a body statement with a concrete obligation ("3 days a week", "must live within", "within N miles", "relocate") keeps the result at none, and a header with only a place decides nothing. It cannot change the parse-correct share, because a missing remote policy never fails a post. The version only decides whether an old result may be reused for identical text: it does not by itself make the sweep recompute stored extractions. Identical post text reuses an existing extraction instead of making a new provider request, through a `raw_text_hash` column on `jobs` (SHA-256 of the normalized text) and a lookup before any provider call; the same post is stored once per source, so the two public feeds measured so far held 99 rows but only 55 distinct texts. The `raw_text_hash` column exists now (schema step, see section 5); the lookup and the reuse are built.
3. `embed_job` computes the embedding of an extracted job (built, Phase 4 PR 3; see "Embeddings").
4. `score_jobs_for_user` / `score_job_for_user` (`services/match_service.py`, built in Phase 4, PR 4; see "Job scoring") retrieve candidates by cosine distance (pgvector), then compute a 0-100 hybrid score (skill coverage, embedding similarity, hard filters) with reasons and missing skills, **computed without any LLM** (Phase 4 uses none: the CV must not reach a hosted provider, and a local model is not needed for this). Stored in `job_matches`. Kept fresh in the background and served by `/api/v1/matches` (PR 5; see "Keeping matches fresh").
5. `draft_email` generates a tailored email using the CV + job; the user edits before sending. **The app never sends emails automatically.** Because the CV never reaches a hosted provider, this draft must be **template-based, or use a local model** (Ollama), never a hosted free-tier one. `HOSTED_ALLOWED_PURPOSES` stays pinned to `{job_post_extraction, connectivity_check}`: do not add a purpose to it for the draft (a test fails if it changes).

### Company boards (`company_board` sources)

A source whose `url` is a company's jobs page on Greenhouse, Lever (also its EU servers) or Ashby.
`board_address.py` accepts only those sites' hosts and reduces what was pasted (also one job's
address) to the page's own address, which is what is stored. `CompanyBoardFetcher` rebuilds the
public API's address from the company's name, so only `boards-api.greenhouse.io`, `api.lever.co`,
`api.eu.lever.co` and `api.ashbyhq.com` are ever contacted; a redirect is refused (0 hops), and
`download.py` applies the same checks as for a feed, with a 10 MB cap (a real listing of 244 jobs
was 3.7 MB; feeds keep 2 MB).

- **Words** (at most 20 of 50 characters per list): a post is kept if its title has one of
  `title_words` and its location text one of `location_words`; an empty list passes everything. Whole
  words, case ignored, optional plural "s", space and hyphen alike. What does not match is never
  stored, so it uses no quota. Of the rest, the 200 newest are read per sync. Changing the config
  clears the etag, so the next sync reads the listing again.
- **No change to the rules.** The post is stored as text with labelled lines the rules already
  read above the body: `Position`, `Company` (Greenhouse says it, else the source's name),
  `Headquarters` (the location and Remote/Hybrid/On-site: the rules' name for that line, kept so
  `RULES_VERSION` did not change), `Salary` (only from the sites' own salary fields) and
  `To apply`. A title such as "Engineer - Canada" loses its last part, as in a feed.
- **Migration** `b3d8f2a6c915` adds the enum value; the downgrade refuses while such a source exists.
- **Dashboard:** "Add a company" and "Change words" on the Sources page (`company-form.tsx`,
  `board-words.tsx`, `lib/board-words.ts`; details in `frontend/README.md`).
- A job the company closes stays stored, as with feeds. Three listings were read by hand while
  building this; no test contacts the sites.

### CV upload (built in Phase 4, PR 1)

- `PUT /api/v1/cv`: the **request body is the file itself** (not multipart), with `Content-Type` `application/pdf`, `text/plain` or `application/octet-stream`; the content decides the format (`%PDF-` at the start means PDF, anything else must be UTF-8 text without NUL bytes), so a wrong header or file name changes nothing. It creates or replaces the caller's one CV and returns `CvRead` (id, `source_format`, `page_count`, `char_count`, the stored masked `text`, timestamps). `GET /api/v1/cv` returns it, `DELETE /api/v1/cv` deletes it (204). There is no CV id in the API, so a user only ever reaches their own; a missing CV is 404. Every endpoint needs a login (401).
- Limits (settings `CV_*`): 2 MB per upload (413 `cv_too_large`, enforced while the body streams in, and from `Content-Length` when it is sent), 10 PDF pages (checked from the page tree **before** any text is extracted), 30,000 characters of text (a longer CV is refused, never cut), 5 uploads per user per 60 s (429). Other errors: 415 `cv_unsupported_type`, 422 `cv_unreadable` (damaged, password-protected, no text such as a scanned PDF, too many pages, too long, PDF read timed out), 503 `cv_busy` (all PDF-reading slots in use). Every message is a fixed phrase.
- A PDF is read by `app/cv/pdf_worker.py` in a **separate Python process** (`python -I`, bytes in on stdin, one JSON line out, no file written, `setrlimit(RLIMIT_AS)` memory cap, `CV_PDF_MEMORY_LIMIT_MB`, 512 MB by default: enforced on Linux, not on Windows, ignored by macOS), started with a hard timeout (`CV_PDF_TIMEOUT_SECONDS`, 10 s) and **killed** when it expires; a thread cannot be killed, so a hostile PDF could pin one. At most 2 PDFs are read at the same moment per API process. **This 2-PDF slot limit is per process** (memory of one API process): with N API processes or instances the real limit is N times higher. The upload rate limit is shared through Redis (section 4, "Rate limits"). The reader is `pypdf` (BSD): keep it updated, because PDF parsers regularly get denial-of-service fixes. Two-column layouts may come out in the wrong order, and scanned PDFs have no text (no OCR).
- Stored text goes through `clean_cv_text` (NFC, line endings, control characters, runs of spaces and blank lines) and `mask_cv_text` (emails, phone numbers, links such as a GitHub or LinkedIn URL). Uploading again updates the same row in one `INSERT ... ON CONFLICT (user_id) DO UPDATE`. Curl examples (a raw body with `--data-binary` and a `Content-Type`, not `-F`) are in `docs/API_EXAMPLES.md`.

### CV skills, suggestions and job preferences (built in Phase 4, PR 2)

- **Skills.** `app/cv/skills.py::find_skills` is `app/extraction/stack.py::find_technologies` (the scanner behind `find_stack`) with the two job-post safeguards off: no 12-technology cap (a recruiter's list is a job-post problem; a CV may name 30) and no customer-list/"X alternative" rule. The dictionary, the aliases and the ambiguous-word rule (swift, rust, ruby... count only when capitalised) are shared, so a CV skill and a job's stack entry are spelled the same, which is what scoring compares. **List context** (CV only; the job rules keep the strict rule): "Go", "R", "C" and the ambiguous words count only as a whole item of a skills-style list, either a line in a section under a heading (Skills, Technologies, Tech stack, Languages, Tools; the section runs to the next blank line, section title or 8 lines) or a comma/slash/"and" line of short items (at most 3 words each; a lead-in clause may stick to the first item) naming at least two other known technologies. So `Skills: Python, Go, SQL` gives all three, while "Go-To-Market" and "go to production" never do. A skill the dictionary lacks is not found; the user adds those by hand. `save_cv` fills `cvs.skills` from the masked text in the same upsert and sets `skills_edited=false`.
- `GET /api/v1/cv/skills` returns `{skills, edited, suggestions, updated_at}`; `PUT /api/v1/cv/skills` with `{"skills": [...]}` replaces the list (one UPDATE, `skills_edited=true`). Names are cleaned (whitespace collapsed, control characters removed), a name the dictionary knows gets its spelling, duplicates ignoring case are dropped, at most 100 skills of 50 characters; a bad body is a 422 with a fixed message. No CV: 404. Uploading a new CV re-extracts and discards the edit. A CV stored before the migration has an empty list until saved or re-uploaded.
- **Suggestions** (`app/cv/suggestions.py`) are computed from the stored text on every read, not stored. Years: the largest believable "N years of experience" phrase (the word "experience" must follow, so "5 years of Python" is ignored); kind of match `years phrase`. Seniority: exactly one level named in the first 3 digit-free lines (`title keyword in the first lines`), else in lines that run until "present/current" (`title keyword in the current role`); bullets and long lines are skipped, two levels in one place give no guess. **They are only shown to the user: nothing scores, filters or ranks with them, and they are not stored or part of the preferences (a test scans `app/matching` and any scoring module and fails if one reads them)** (a heuristic guess must not silently decide what a person sees). The seniority words live in `app/extraction/seniority.py`, shared with the job rules (the CV code cannot import `rules.py`, which reaches the network layer).
- **Preferences.** `GET /api/v1/preferences` (empty defaults with `id`/`updated_at` null before the first save, no row created) and `PUT /api/v1/preferences` (saves explicitly; the body replaces everything, a field left out is cleared). Fields: `seniority_levels`, `remote_policies`, `min_salary` with `salary_currency` and `salary_period` (all three or none, else 422; currency upper-cased, 3 letters), `notes` (at most 2,000 characters, cleaned and masked like a CV, blank becomes null). Lists drop duplicates and keep order. No other code writes this table; nothing infers preferences from behaviour.

### Embeddings (built in Phase 4, PR 3)

- **What and where.** `EMBEDDING_PROVIDER` is `none` (default: nothing is embedded), `fastembed` (the real model) or `fake` (dev only, refused in production); a blank value in an old `.env` means `none`. The model is `BAAI/bge-small-en-v1.5` run by fastembed with onnxruntime; fastembed maps that name to the **int8** build in the repo `Qdrant/bge-small-en-v1.5-onnx-Q` (66 MB, MIT). Vectors have 384 dimensions (`vector(384)`, a constant `EMBEDDING_DIM` in `app/models/job.py`), are normalised, and compare by cosine distance. No vector index yet: an exact scan is fast at this size, and HNSW is decided with the similarity query (PR 4/5).
- **Identity.** `embedding_model` holds `name@revision` (`EMBEDDING_MODEL` + `EMBEDDING_MODEL_REVISION`, a 40-character Hugging Face commit hash that is **pinned**: the Dockerfile downloads exactly that revision, the runtime loads exactly that folder, never a branch). `embedding_text_hash` is the SHA-256 of the model id plus the exact text embedded. A check constraint requires vector, model, hash and `embedded_at` to be all set or all NULL. A vector from another model or revision is *stale*, never mixed.
- **What is embedded.** A job: its title, company, seniority, remote policy and stack, then the first 1,800 characters of the post. A CV: its (masked) text cut into chunks of at most 2,500 characters at line breaks, the first 6 chunks only (about 15,000 characters; the model reads about 512 tokens each), one vector per chunk, averaged and scaled to length 1. A longer CV is cut at 6 chunks and a log line carries **counts only** (user id, chunks, kept). The CV's other limit: the average of many chunks blurs; scoring also uses skill overlap.
- **The service** (`services/embedding_service.py`, no LLM or HTTP imports). `embed_job` / `embed_cv`: read in one short transaction, hash, skip if the stored vector is for this exact text and model (`unchanged`, and `embedded_at` is refreshed so the sweep leaves it), copy the vector of another job with the identical text and model (`copied`), otherwise run the model with **no transaction open** and write with a compare-and-set (a job: `extraction_attempts` and `extracted_at` unchanged; a CV: `content_hash` unchanged). Zero rows means the row changed while the model ran: the vector is dropped (`lost_race`) and whoever changed it queued its own run. Only jobs with `extraction_status = extracted` are embedded.
- **Tasks.** `embed_job(job_id)` is queued by the `extract_job` task after every outcome that can leave a usable job (not after `not_found`, `failed`, `not_a_job`, `lost_race`, `skipped_locked`); `embed_cv(user_id)` is queued by `PUT /cv` through an injected queue (the CV code imports no `app.tasks`); a failed publish only logs. `sweep_embeddings` (beat, every 5 minutes, runs on the main worker because it only reads the database and publishes) queues up to 100 extracted jobs without a vector, then jobs whose model differs or whose `embedded_at < extracted_at`, and CVs without a vector, with another model, or with `embedded_at < updated_at`; one pass, no retry loop. With `EMBEDDING_PROVIDER=none` nothing is queued.
- **Processes.** Two Celery queues: the main worker reads only `celery` (`--queues=celery`); the `worker-embed` service reads only `embed` (`--concurrency=1`, `mem_limit: 512m`, `--max-memory-per-child`), and **only it ever loads the model**. A test imports the API, beat and main-worker modules in a clean interpreter and checks `fastembed`, `onnxruntime`, `tokenizers`, `PIL` and `huggingface_hub` are not loaded; another checks that only `fastembed_embedder.py` imports them. The model runs one text at a time (batch size 1: same speed on one thread, peak 276 MB instead of 790 MB at batch 16).
- **Offline.** The weights are in the image (`/models`, the Hugging Face cache layout), the image sets `HF_HUB_OFFLINE=1` and `FASTEMBED_CACHE_PATH=/models`, `FastEmbedder` also sets it and turns onnxruntime's telemetry off, and `worker-embed` is on a Compose network with `internal: true` (it reaches `db` and `redis` over it, and has no route to the internet nor to the api). Importing fastembed also imports Pillow, requests and huggingface_hub (they cannot be left out), which is why the network is closed rather than trusted. `worker-embed` also has `LLM_PROVIDER=none` and no `GEMINI_API_KEY` whatever `.env` says.
- **The image.** One image for all four app services. The build argument `EMBEDDING_MODEL_DOWNLOAD` is `1` in `docker-compose.yml` (a local build bakes the weights in) and `0` in the Dockerfile (the CI `docker-build` job downloads nothing and never contacts Hugging Face); `EMBEDDING_MODEL_DOWNLOAD=0 docker compose build` skips it locally. A test checks the Dockerfile revision equals the settings default. The 18 Linux packages that fastembed and pgvector add (onnxruntime 80 MB, numpy 67 MB, Pillow 22 MB, tokenizers 12 MB, ...) take the image from 311 MB to about 603 MB, plus 65 MB of weights.
- **Real-model tests** are marked `model` (`addopts = -m 'not model'`), never run in CI, and run in Docker with the network off (command in the docstring of `tests/integration/test_fastembed_model.py`). Everything else uses `FakeEmbedder`.
- **Deployment:** the migration needs a role that can `CREATE EXTENSION vector`; see `docs/DEPLOYMENT.md`.

### Job scoring (built in Phase 4, PR 4)

Full description, the calibration output and the worked example are in `docs/MATCHING.md`. No LLM, no network, no new dependency.

- **The formula** (`app/matching/scoring.py`, pure): `score = round_half_up(100 * (w_skills * skill_coverage + w_embedding * similarity))`, capped at `MATCH_FAILED_FILTER_CAP` (30) when a hard filter failed. `skill_coverage` = job stack entries the CV has / distinct job stack entries, compared through `canonical_name()` (aliases, case-insensitive; an unknown entry as folded text). `similarity = clamp((cosine - floor) / (ceiling - floor), 0, 1)` with `cosine = 1 - (job.embedding <=> cv.embedding)`. Required and optional skills weigh the same: job stacks do not separate them.
- **Settings, fixed before any evaluation**: `MATCH_WEIGHT_SKILLS` 0.6, `MATCH_WEIGHT_EMBEDDING` 0.4 (must add up to 1), `MATCH_SIMILARITY_FLOOR` 0.715 and `MATCH_SIMILARITY_CEILING` 0.86 (the P50 and P99 of the cosine of 5,000 random pairs of 102 stored jobs with distinct text, `scripts/calibrate_similarity.py`, no relevance judgement; the synthetic CV is reported against the same jobs, never used to tune), `MATCH_FAILED_FILTER_CAP` 30, `MATCH_CANDIDATES` 200. All are part of `inputs_hash`; a change of the formula or a constant in the code bumps `SCORER_VERSION` (`score_v1`).
- **Hard filters** return `pass`, `fail` or `unknown`; `unknown` never fails and never changes the score: remote policy and seniority against the user's lists (empty list or a post that does not say: `unknown`), salary per year (month 12, week 52, day 260, hour 2,080; currencies never converted; judged by the top of the range; fails only when a stated maximum is below the minimum). A failed filter caps the score at 30 and sets `filters_failed`; `GET /matches` hides those rows unless `include_filtered=true`.
- **Missing inputs**: no job stack or no CV skills gives the embedding all the weight, no usable vector or a post that does not look English gives the skills all the weight, and with neither there is no score and no row (a row that existed is removed). `looks_english` is a pure stopword ratio (threshold 0.10, fixed from invented posts in five languages only, `tests/language_posts.py`). The explanation says which case applied (notes are fixed codes).
- **The explanation** (`job_matches.reasons`, `MatchReasons`, `extra="forbid"`): matched and missing skills (the job's own stack entries, at most 30 names of at most 100 characters), a count of the CV's skills, each filter with the values it compared, the components, configured and effective weights, notes and the scorer version. No CV text, no preference notes.
- **Writing**: `inputs_hash` covers the CV's skills and vector identity, the five scored preference fields (not the notes), the job's scored fields, vector identity, `raw_text_hash` and rules version, the scorer version and the settings above. A run skips a job whose stored hash is equal and upserts with `ON CONFLICT (user_id, job_id) DO UPDATE ... WHERE inputs_hash <> EXCLUDED.inputs_hash`.
- **Retrieval**: the user's extracted jobs with a vector of the current model, ordered by `embedding <=> cv_vector`, then those not embedded yet (newest first, scored on skills until they are), limited to `MATCH_CANDIDATES`; a job whose vector is of another model is left out; an exact scan, no vector index (an HNSW index returned 0 of a user's 50 jobs in a measured test, because it filters after the search). A CV without a usable vector scores the newest jobs on skills alone.
- **Whose matches**: every repository function takes the `user_id`; jobs are reached through `sources.user_id`; `list_matches` joins jobs and sources again; one job of another user is the same `NotFoundError` as a missing one.
- **Privacy**: `app/matching/` and `services/match_service.py` import no `app.llm`, `app.tasks`, `app.cv` or HTTP client (import test); the service selects only the CV's `skills`, vector and vector identity and the preferences without `notes` (a test records the SQL); `CvFacts` and `PreferenceFacts` have no field for either text; the display-only suggestions are not read (the existing scan now covers every `*match*` module); logs carry counts only; a canary in the CV text, a CV skill and the notes never reaches a log line, `reasons` or `missing_skills`.

### Keeping matches fresh (built in Phase 4, PR 5)

Full description in `docs/MATCHING.md`, section 9. Scores are computed in the background, stored in `job_matches` and only read by the API; **reads never recompute**.

- **The request is stored first.** Anything that makes a user's matches stale raises `match_status.requested_seq` in the same transaction as the change (a CV upload, `PUT /cv/skills`, `PUT /preferences`, `DELETE /cv`, a job embedded or, with embeddings off, extracted, `POST /matches/rescore`, and the sweep when the scorer fingerprint changed). A run reads `requested_seq` when it starts and sets `finished_seq` to that number when it ends, so a change that arrives during a run leaves the user pending. Redis only delays and coalesces messages: a lost message or a Redis outage cannot lose a request.
- **Tasks** (main `celery` queue, no model): `score_user_matches(user_id)` (the only argument is the user id; soft 60 s / hard 90 s; retries only database and Redis errors) and `sweep_matches` (beat, every 5 minutes, one pass). A publish waits 5 s and is dropped when one was published for the user in the last 5 s, i.e. while that task has not started (`match:queued:<user id>`, `SET NX EX`; the window must never outlast the countdown), so a burst is one task. A per-user Redis lock (`lock:match:<user id>`) only saves work: `begin_run` refuses a second run while one is in progress, and the write step checks its inputs.
- **A run** (`services/match_runner.py`): `begin_run` (short transaction) -> read and end the transaction -> compute the scores (no transaction, no lock) -> one short write transaction that locks the CV and preferences rows `FOR SHARE`, re-reads their timestamps and compares them with what was read, and writes nothing if either changed (the user stays pending) -> upsert, delete unscorable matches, finish, commit. After a **complete** run (all candidates, inputs unchanged, at least one candidate) matches for jobs no longer among the candidates are deleted; a skipped or aborted run deletes nothing.
- **Failures:** a database or Redis outage is raised so Celery retries; any other exception is counted (`failure_count`, code `unexpected_error`, the log has the exception type only) and after 3 in a row the sweep leaves the user alone (state `failed`) until the user saves something or calls `POST /matches/rescore`.
- **The sweep** (`services/match_sweep.py`): requests users with a CV and no status row; requests up-to-date users whose fingerprint differs (at most 50 per pass, publishes spread over 60 s); queues users whose request has waited over 2 minutes, **at most once per 5 minutes per user**, never during a run, never after 3 failures; and requests up-to-date users who own a job embedded after their last run finished (recovers a request that was never recorded; same caps, at most 100 per pass).
- **API** (`/api/v1/matches`, all need a login): `GET /matches` (ranked by score then newest job; `min_score`, `include_filtered`, `source_id`, `limit` max 100, `offset`; returns `items`, `total`, `limit`, `offset` and a `scoring` object; each item has `note_codes`, the explanation's fixed note codes, or null when the stored explanation cannot be read), `GET /matches/status`, `GET /matches/{job_id}` (the stored explanation exactly as stored, plus a fixed sentence per note; 404 for another user's job, a missing job and a job with no match, all the same), `POST /matches/rescore` (202 `queued` / `already_pending` / `already_running`; own rate-limit bucket with the `SYNC_RATE_LIMIT_*` numbers; 404 without a CV; 503 and nothing changed if the queue is down). `scoring.state` is `up_to_date`, `pending`, `running`, `no_cv` or `failed`; `scoring.embeddings_enabled` is false with `EMBEDDING_PROVIDER=none` (the dashboard then says once that scores are skills only, and otherwise badges a card whose notes include `no_embedding` or `not_english`; the badge labels the stub-post defect, it does not fix it). While pending, the previous scores are returned unchanged. The response models list every field and a test pins the exact key set: the job's public fields, no `raw_text`, nothing that could carry CV text, skills or notes.
- **A deleted CV** removes the user's matches in the same transaction. **A replaced CV** keeps the old scores visible, flagged pending, until the run rewrites or removes them.
- **With `EMBEDDING_PROVIDER=none` scores are skills-only**, and every explanation says so (note `no_embedding`). `PUT /cv` then requests scoring itself; with embeddings on, `embed_cv` does when the vector is stored.
- **Privacy:** tasks, Redis keys and `match_status` carry user ids, counters and fixed codes only. A canary test (CV text, a CV skill, the notes) follows `PUT /cv`, skills, preferences, the run, the task arguments and every match endpoint, and checks the responses, the logs, the stored rows, the recorded SQL and the LLM clients. The scoring task, the match services and the matches router load no `fastembed`, `onnxruntime` or `tokenizers` (clean-interpreter test).

### Applications (built in Phase 5, PR 1)

The user tracks the jobs they apply for. **The app never sends anything**: the user applies by hand
and moves the card. A job nobody acted on is "new": it has no application, so `new` is not a status.

- **Tables** (migration `a4d7e19c2b60`): `applications` and `application_events`, see section 5.
  `status` is the Postgres enum `application_status` (`shortlisted`, `applied`, `replied`,
  `interview`, `offer`, `rejected`). A user tracks a job once (unique `(user_id, job_id)`).
  **An application outlives its job** (migration `b7e4c1a9d352`): deleting a job (for example with
  its source) sets `job_id` to NULL and leaves the application, its notes, draft and events, with
  the copy of the job's title, company, apply link, apply email, feed name and post link
  (`services/application_snapshot.py`). Adding the same feed again does **not** re-link old
  applications: its posts are new jobs, so a job tracked again appears on the board twice. The
  downgrade refuses to run while any application has no job. Deleting a user deletes everything;
  deleting an application deletes its events. The database also checks the sizes of `notes` (5,000 characters) and
  `email_draft` (10,000). There is no `sent_at`: the events say when a status was reached.
- **Statuses move freely.** Any status may move to any other (a rejection can come at any stage, and
  a mistake can be undone); every real change adds one event in the same transaction, naming the
  status that was really there before it (the row is locked `FOR UPDATE` while it changes). Sending
  the current status again adds nothing. Tracking starts with one event whose `from_status` is NULL.
- **Reminders** (`follow_up_on`, migration `a7c4e1f9b362`): becoming `applied` (by a move or when
  tracking starts) sets it to 7 days after today in UTC, any other real move clears it
  (`application_service.default_follow_up`), and a `follow_up_on` in the same `PATCH` wins. It can
  be set or cleared alone in any status and adds no event. `GET /applications?due_by=DATE` lists
  what is due on that day or before, oldest first; the client passes its own today. Nothing is sent.
  Applications from before the migration have none. Web: `follow-ups.tsx` ("Time to follow up"
  above the board), `follow-up-date.tsx` (the picker on an application's page), `lib/follow-up.ts`.
- **API** (`/api/v1/applications`, all need a login, another user's id is a 404 never a 403):
  `POST` (201; `status` defaults to `shortlisted`; a job already tracked is 409 `already_tracked`
  with the existing `application_id` in the body, one of the few errors with an extra field, see
  `DomainError.extra`), `GET` (`status`, `due_by`, `limit` max 100, `offset`; `items`, `total`, `limit`,
  `offset` and `counts` for all six statuses, which ignore the filter so a board labels its columns
  from one request), `GET /{id}` (with the notes, the draft and the events, oldest first),
  `PATCH /{id}` (only the fields sent change; `notes` or `email_draft` null or blank clears it;
  `status` cannot be null; an empty body is 422), `DELETE /{id}` (204). A card carries `job`, the job's
  public fields (the same `MatchJobOut` as a match: no post text), or null once the post was
  deleted; `snapshot`, the copy of it (title, company, apply link and email, feed name, post link); the
  user's own match score or null; and `has_notes` / `has_draft`, never the text. The response models list every field and a
  test pins the key sets.
- **Privacy.** The notes and the draft are the user's own words, so like the CV they are personal
  data: never logged, never sent to a provider, hidden from `repr`, absent from every list and every
  error response (a 422 never echoes them). They are **not masked** (unlike a CV): they never leave
  the system, and masking a recruiter's email in the user's own notes would make them useless. The
  application modules (model, schemas, service, router) import no `app.llm`, `app.tasks`, HTTP client
  or `logging` and never call `print` (tests: `test_applications_isolation.py`), and the scoring
  path never names `Application.notes` or `email_draft` or imports the application service
  (`test_matching_isolation.py`). A canary test follows a marker through the list, a log and a 422.
- The email draft and the board are described below. Examples: `docs/API_EXAMPLES.md`.

### Email drafts (built in Phase 5, PR 2)

`POST /api/v1/applications/{id}/draft` returns `{subject, body, mailto}`: a **template**, no model.
Nothing is stored or sent; the user edits the text and saves what they keep with
`PATCH /applications/{id}` (`email_draft`).

- **Facts used:** the job's title, company and apply email (from the application's copy, without
  the skills sentence, once the post was deleted), and the skills the CV and the job both
  name (`app/drafts/email.py::shared_skills`: the job's stack entries that the CV's skill list also
  has, compared through the technology dictionary, in the job's order, at most 8); and from the
  user's saved details the name, the LinkedIn, GitHub and portfolio links and the projects.
  `matching_projects` picks at most 2 projects, most skills in common with the job first (equal
  counts keep the user's order); a job with no stack, or a deleted post, gets the first project,
  and a stack no project shares gets none. The service (`services/draft_service.py`) selects only
  `Cv.skills` and those profile columns: never the CV text, the phone, the email address or the
  rest of the details, and never the application's notes. Seniority and remote policy are not used (the title carries the seniority,
  and a remote line would claim a wish the user never stated).
- **The template** (`render_email`, pure, English only): greeting, one sentence naming the role and
  company, one sentence listing the shared skills, the projects in the user's own words under
  "Projects I have worked on:", "My CV is attached", thanks, and the sign-off: the saved name
  (`[Your name]` when none is saved) and the links. A sentence that needs a missing fact is left
  out, so a draft never holds an invented claim or a bracket to fill, except the name. The job's fields are collapsed to one
  line and capped at 200 characters.
- **`mailto`:** built only when the post has an apply email (otherwise null); subject and body are
  fully percent-encoded, so a title with `&bcc=` cannot add a header.
- **Privacy:** `app/drafts/` and the draft service import no LLM, HTTP client, task or logging, and
  never name `Cv.text`, `Application.notes` or `email_draft` (tests in
  `test_applications_isolation.py`); `HOSTED_ALLOWED_PURPOSES` is unchanged. A canary test checks
  that a marker in the CV text and in the notes never reaches the response or the logs.

### The board in the dashboard (built in Phase 5, PR 3)

Details in `frontend/README.md`. No new dependency and no drag-and-drop library.

- **`/applications`**: one column per status with the API's `counts`, side by side on a wide screen
  and stacked on a phone. One request carries the board (`limit=100`, most recently changed first);
  the page says when there are more. A card moves through its "Move to" menu.
- **View original post** on match and job cards and on an application's page (`apply-links.tsx`):
  the job's `post_url`, checked by `safeWebLink`, left out when the apply link opens the same page (`samePage`: `utm_` tracking is ignored).
- **"Did you apply?"** (`did-you-apply.tsx`, `job-actions.tsx`): asked after an apply link or email was
  opened, for a job that is untracked or shortlisted. Only "Yes" saves (status `applied`, through the
  existing `POST` / `PATCH /applications`). An unanswered question is remembered in the browser
  (`lib/apply-clicks.ts`: job id, title, time; newest 20; `localStorage`, the only file ESLint allows it in;
  emptied at sign-out, account deletion and when another account signs in) and asked again above the
  board (`unanswered-clicks.tsx`). The API never sees the list.
- **Track** on match and job cards. Items of `GET /matches` and `GET /jobs` carry
  `application_id` and `application_status` (null when not tracked), filled by the routers with one
  query per page (`application_service.tracking_for_jobs`): the scoring path must not import the
  application service.
- **`/applications/{id}`**: status menu, notes and draft editors with their own Save buttons,
  "Write a draft" (asks before replacing text; nothing is saved until Save; the text is
  `Subject: ...`, a blank line, the body), Copy, "Open in mail", the history and "Stop tracking".
  "Open in mail" is built in the browser from the editor's text (not the API's `mailto`, which
  holds the untouched template), only for one plain address (`safeMailLink`).
- **Allow-list**: six application calls; the update takes a 96 KB body.

### Extraction accuracy evaluation (the pass rule)

This rule is fixed BEFORE any post is labelled, so the target cannot be tuned to the result. It is
measured by hand (`scripts/eval_label.py` to label, `scripts/try_extraction.py --eval` to score);
CI never labels or scores real posts, and the scoring never makes a provider request.

**What is labelled.** N=30 posts (`--n`, a fixed `--seed`) from one source, with distinct
`raw_text_hash`, labelled blind (the system's extraction is never shown). A blank label field means
"the post does not say". Stack: list every technology the post names, required or optional.
Salary follows the rules' conventions: a single amount is min = max, "up to X" is max only, "from X"
or "X+" is min only.

**What counts as a stack label.** An entry counts only if it is the name of a product, language,
framework, library, database, cloud service or protocol that someone would list on a CV. Practices,
methods, domains, standards (SOC 2, ISO 27001) and abstract nouns are excluded, and the lists in
`scripts/eval_clean_policy.toml` encode the borderline calls (`scripts/eval_clean_labels.py --policy`
applies them). The lists were fixed before scoring and without looking at any extraction: the cleaner
reads only the labels file.

**Two outputs are scored the same way:** the stored extraction (the job's database columns) and the
rules recomputed offline from `raw_text`.

**Outcome of one field**, in one of five buckets: both blank = correct (correctly absent); same
value = correct; different value = wrong; label has a value and the system is blank = missing; label
is blank and the system has a value = invented.

**Normalisation** (both sides): Unicode NFKC, casefold, collapse whitespace, strip surrounding
punctuation and emoji. Title: also remove gender markers such as `(m/f/d)` and treat `- – / | ,` as
spaces; the match is then exact (no fuzzy match, no "contains"). Company: the same, plus legal
suffixes at the end (inc, llc, ltd, gmbh, ag, bv, sa, plc, corp, co). Stack entries go through
`canonical_name()` (`app/extraction/stack.py`); an entry the dictionary does not know is compared as
its casefolded, whitespace-collapsed text. Enums compare as enum values (`on-site` is `onsite`);
currency is an upper-case ISO code; amounts are exact integers.

**Title convention.** The title label is the role title without the company prefix, and the company
goes in the company label: a headline "Acme Corp: Senior Backend Engineer" is title `Senior Backend
Engineer`, company `Acme Corp`. This is the scoring's normalisation applied as written, not a
loosening of it: it removes gender markers and turns `- – — / | ,` into spaces, but it does not
remove a company prefix and does not treat `:` as a separator, so a title that still carries
"Acme Corp: " never matches a title without it. The rules split a "Company: Role" headline the same
way. The labels were corrected from the post text alone, before any scoring, by
`scripts/eval_fix_labels.py` (headline split, seniority word in the title, salary amounts and period
words found in the text, stack entries not in the text removed and none added; `remote_policy` is
left as labelled). It reads only each post's id and text, never an extraction. The earlier versions
are kept as `labels.raw.json` (before the stack cleaner) and `labels.clean-v1.json` (before this fix).

**Second pass over the labels.** After the first accuracy run was diagnosed, the labels were completed
a second time by `scripts/eval_complete_labels.py`, under rules fixed in the script before anything was
written and described in its docstring (the stack rules were revised twice after dry-runs showed
false adds, such as a "Go-To-Market" read as Go or an employer's name ("Databricks", "Maven" for
"Maven Clinic") read as a technology, which is now ignored everywhere in the post; the labels were not
written before either revision, and the script has a `--max-adds-per-post` safety limit): a missing salary amount or currency is filled only when the post states it
(`CAN`/`CAD` gives CAD), and a stack entry is added only when it is on the allow-list or in the stack
dictionary, appears as a whole word in the post outside a customer list or an "X alternative" phrase,
is not on the deny list, and the post names 12 or fewer technologies (swift, rust, ruby, unreal, dart,
flask, rails, celery and jest need a capital letter, and are flagged in the change table). It reads
only each post's id and text, never imports the extractor's rules, and keeps the first-pass labels as
`labels.pass1.json`. **The first-pass score is kept and reported next to the second-pass score**
(`docs/ACCURACY.md`), because the first-pass labels left out technologies and salary parts the post
states, so part of the first run's errors were label omissions, but the second-pass rules were written
after seeing the diagnosis and mirror some of the extractor's `rules_v2` rules; a score on the
completed labels is therefore not independent evidence, and the first-pass score stays the baseline.

**A post parses correctly when all of these hold:**
1. Title: the system has one and it matches the label.
2. Company: it matches, or the label has none (an invented company does not fail the post, but it
   is counted as an invented value for the gate below).
3. Stack: the system has no entry outside the label and at least 70% of the label is found (an empty
   label passes recall trivially; any system entry then fails).
4. Remote policy, salary and seniority: missing or correct. A wrong or invented value fails the post.
   Salary is correct only when every non-blank component (min, max, currency, period) matches; a
   blank component never fails.

**Target: at least 90% of the labelled posts parse correctly, on this sample** (30 posts, one source,
a fixed seed). It is not a claim about accuracy in general. The result is printed with a Wilson 95%
interval, because 27 of 30 still leaves a wide range; the target is judged on the point estimate.

**Invented-values gate:** if more than 10% of the labelled posts contain any invented value (company,
a salary component, seniority or remote policy), the evaluation reports FAIL whatever the
parse-correct share is. An invented company counts here even though it does not fail the post.

**Reported next to the verdict** (not part of the pass rule): per-field accuracy, and per-field recall
on non-blank labels (how often a non-blank label value is found correctly); counts of wrong, missing
and invented values; stack precision, recall and F1 (micro-averaged); the stack dictionary-gap count
(label entries unknown to the dictionary, which cost recall without being a rule miss); and the
number of posts excluded, with the reason (stale hash, blank title label, skipped). Excluded posts
are not scored; the share is computed over the posts that remain.

**Scoring rules:** the score must be explainable. Always store `reasons` and `missing_skills`. Cache results; don't re-score unless the CV or job changed.

---

## 7. LLM guidelines

- **No paid API is used anywhere**, and no key for one belongs in this repo. Providers are a free Gemini key (billing left off on that project) or a local Ollama. `LLM_PROVIDER` is `none` (rules only, the default), `gemini`, `ollama` (reserved) or `fake` (development only; refused in production). `LLM_EXTRACTION_ENABLED` is a kill switch and is off by default.
- **Privacy: only public job-post text may be sent to a hosted free-tier provider. A CV and any other personal data are never sent to one.** A free tier may use what it receives to improve its products and humans may read it. Emails and phone numbers are removed from a post before it is sent. The rule is enforced in code: every request declares a `Purpose`, and `GuardedClient` refuses to send personal data or an unlisted purpose to a provider that is not `local`. The only other hosted purpose is `connectivity_check` (a fixed harmless sentence for the script's `--ping`); it is also the only one allowed to leave the provider's retention default (`store=None`), so `GuardedClient` accepts it only when the input equals the fixed `PING_INPUT` exactly, the system text is empty or `PING_SYSTEM`, and there is no schema: job text can never travel under it. CV work may use only a local provider, and Phase 4 uses no LLM on a CV at all. The rule has four layers: (1) a test pins `HOSTED_ALLOWED_PURPOSES` to exactly two purposes; (2) `Purpose.CV_ANALYSIS` exists but is on no allow-list, and a test shows `GuardedClient` refuses every non-allowed purpose for a hosted provider; (3) a test checks that `app/cv/`, `services/cv_service.py`, `services/preferences_service.py` and the CV and preferences models/schemas (and, directly, both routers) import no `app.llm`, `app.tasks`, HTTP client or LLM SDK, directly or through other `app` modules, and a second one that the embedding path (`app/matching/`, `services/embedding_service.py`, `tasks/embedding.py`, `tasks/common.py`) imports no `app.llm` or HTTP client, even indirectly (so `tasks/embedding.py` can never import `tasks/jobs.py`), and a third that the scoring path (`matching/scoring.py`, `reasons.py`, `inputs_hash.py`, `services/match_service.py`, `match_status_service.py`, `match_runner.py`, `match_sweep.py`, `match_query_service.py`, `repositories/match_repository.py`, `models/job_match.py`, `models/match_status.py`, and `tasks/matching.py`) does the same and never names `Cv.text` or `JobPreferences.notes`; the embedding worker is also on a network with no route to the internet, and has no LLM configured; (4) a canary test plants a unique marker in a CV, in the edited skills and in the preferences notes, and checks it never appears in an LLM call, a log record or an error response, and a fifth test follows a stored CV through `embed_cv` the same way (the embedder receives masked text only, logs carry counts). **Storing a CV:** text only (emails, phones and links masked; names cannot be masked reliably and stay), the original file is discarded and never written to disk (the upload is read as the raw request body with a hard byte cap, not as multipart, because Starlette spools multipart files over 1 MB to a temporary file; a test sets the temp directory to an empty folder and checks it stays empty). **Never logged:** logs carry user id, format, page count, character count and timing; error messages are fixed phrases chosen by the service (a PDF parser's message can quote the file). **Backups and run records:** a `pg_dump` backup contains the `cvs` table, the details for job forms (`application_profiles`), the preference notes and the application notes and email drafts (`docs/DEPLOYMENT.md`, "Backups"; `*.dump` and `jobradar-*.sql` are git-ignored and rejected by the same check), and any run record or script output may too; keep them outside the repository (`.local/` is git-ignored, `*.pdf` is git-ignored, and `scripts/check_no_cv_files.py` rejects a PDF or a CV-named non-code file outside `tests/fixtures/cv`, in pre-commit and in the test suite). Only invented CVs (`tests/fixtures/cv`) are used in tests, docs and screenshots.
- Model names come from settings (`LLM_MODEL_EXTRACTION`), not code. They change often: check the provider's current model list.
- Prompts live in `app/llm/prompts.py` as versioned constants (`EXTRACT_JOB_V1`). Bump the version when changing wording and note it in the commit.
- Request JSON-only output with a schema and validate with Pydantic. Do not send sampling parameters such as `temperature`: current models ignore or reject them.
- Budgets are counted in provider **requests**, not money: per-user and global daily caps, a per-minute throttle, and a shared cooldown after a 429. A 429 never fails a job; it stays pending. Counted from the `llm_usage` table through a reservation row made before each call (section 5, "Extraction state"); the defaults are small on purpose and have no ceiling tied to one model. Built: one adapter call is exactly one HTTP request with no hidden retries, so every request can be counted.
- Timeouts everywhere (one request 20 s by default, at most 25 s; a run makes at most 2 requests and has an overall deadline, both enforced by the enrichment service). Adapters never follow redirects, send the key in a header only, and never log or store request text, response text or provider error bodies. Log provider, model, token counts, timing and outcome.
- **Tests must never call a real provider.** Use `FakeLLMClient` (`app/llm/providers/fake.py`) or an `httpx.MockTransport`; the network guard enforces it.

---

## 8. Coding conventions

- **Type hints on everything**; `mypy --strict` must pass for `app/`.
- Use `ruff` for linting and formatting (line length 100). Run before every commit.
- Naming: `snake_case` functions/vars, `PascalCase` classes, `UPPER_SNAKE` constants. Schemas end with `Create`, `Update`, `Read`, `Out` as appropriate.
- Prefer small functions (<40 lines) with a single responsibility. Docstrings on all public services (Google style, brief).
- No bare `except:`. Catch specific exceptions; raise domain exceptions from services and map them to HTTP errors in `core/exceptions.py`.
- Use `logging` (structured), never `print`. **An exception's message is never logged**
  (`app/core/logging.py`): it can quote the values that caused it (SQLAlchemy's parameters,
  Postgres's `Failing row contains (...)`, which for a CV or an application is the user's text).
  The log has the type, the traceback and, for a database error, the SQLSTATE, constraint, table
  and column. This covers the API, Uvicorn's and Celery's own lines. Every engine also sets
  `hide_parameters=True` (a test checks). **Not covered:** an error that ends a process before
  logging is set up or outside it (a failing migration, a manual script) is still printed by
  Python with its message.
- Use `pathlib`, f-strings, `dataclasses`/Pydantic over dicts for structured data.
- Use timezone-aware UTC datetimes only.
- No wildcard imports. Keep imports sorted (ruff handles it).
- API: RESTful, versioned under `/api/v1`, consistent error shape `{ "detail": ..., "code": ... }`, pagination on list endpoints (`limit`, `offset`).

---

## 9. Testing

- `pytest` with `pytest-asyncio`; **≥ 80% line coverage** on `services/`, `matching/`, `llm/`, enforced by CI (the "Coverage floors" step runs `coverage report --include=... --fail-under=80` for each, on the data of the pytest step; `tests/unit/test_ci_config.py` keeps the step in place).
- Unit tests: services, scoring logic, parsers (pure functions, no I/O).
- Integration tests: API endpoints via `httpx.AsyncClient` against a real test Postgres (transaction rollback per test).
- Create test data with the shared helpers in `tests/` (`extraction_helpers.py`, `task_helpers.py`, `auth_helpers.py`). No shared mutable state between tests.
- Write tests **alongside each feature**, not after. A feature is not done without tests.
- Mock: LLM providers, Telegram, outbound HTTP. Never hit the network in tests.
- **Tests never use a real Redis or broker** (nor any real network service except the test DB). Use `FakeTaskQueue` / `FakeSourceLocks` / `FakeCooldown` (`tests/fakes.py`) through dependency overrides or arguments, and point any Redis setting at `UNREACHABLE_REDIS_URL` (a port where nothing listens). `tests/network_guard.py` enforces this for every test: any other connection raises `NetworkAccessBlockedError`. CI has no Redis service on purpose, and every CI job has a `timeout-minutes`.

---

## 10. Commands

```bash
# setup
uv sync
cp .env.example .env

# run everything in containers: web (the dashboard, http://127.0.0.1:3000; its own image, never given .env), api (the
# only one that migrates, http://localhost:8000), worker (queue `celery`), worker-embed (queue `embed`, no route to the
# internet), beat, db and redis (only web and api publish a port)
docker compose up --build
# never scale beat: exactly one scheduler must run (`--scale worker=N` is fine)

# a SECOND stack for a short tunnel demo (own project name, volume, images and env file `.env.demo`;
# ENV=production, no model, sign-up closed, only the dashboard published on 127.0.0.1:3200). Steps,
# warnings and teardown (`down -v`, always with -p) are in docs/DEMO_TUNNEL.md; the tunnel is opened by hand.
docker compose -p remote-job-radar-demo -f docker-compose.yml -f docker-compose.demo.yml --env-file .env.demo up --build -d

# the stack for ONE Linux server (Caddy, https, required secrets; NOT deployed, see docs/PRODUCTION_SERVER.md). Copy
# .env.prod.example to .env.prod first; always pass the env file:
docker compose -f docker-compose.prod.yml --env-file .env.prod up --build -d
# deploy/backup.sh [--exclude-cv-data] makes an age-encrypted dump (public keys only); deploy/restore.sh --identity KEY FILE
# restores it into a NEW database on the machine where you run it; deploy/health-check.sh pings a dead-man's-switch URL.

# or run on the host: needs your own Postgres/Redis, set in .env (DATABASE_URL, REDIS_URL)
uv run alembic upgrade head
uv run uvicorn app.main:create_app --factory --no-proxy-headers --reload
uv run celery -A app.tasks.celery_app worker -l info    # runs the tasks (Linux/macOS)
uv run celery -A app.tasks.celery_app beat -l info      # sends them on schedule (one instance only)
# Beat also sends sweep_extraction, sweep_embeddings and sweep_matches every 5 minutes; the worker runs
# extract_job and score_user_matches (no model: only worker-embed loads one). The worker needs
# the LLM_* / GEMINI_* settings like the api: in Docker all three read the same .env (env_file),
# on the host export them for the worker too. Keep LLM_EXTRACTION_ENABLED=false until you mean
# to ask a provider: with it off the worker still runs the rules and never contacts a model.
# Windows host-run worker: Celery's default prefork pool does not work on Windows, use solo:
uv run celery -A app.tasks.celery_app worker -l info -P solo
# NOTE: with -P solo neither the soft (60 s) nor the hard (90 s) task time limit is enforced and
# only one task runs at a time (CELERY_WORKER_CONCURRENCY is ignored). A feed fetch is still
# bounded by its own 20 s deadline. The Docker worker runs on Linux with prefork, so it has both.

# Real embedding model tests (marked `model`, never run by CI): the image has the weights, so run them there with the
# network off. See the docstring of tests/integration/test_fastembed_model.py for the exact command.
# `docker compose up --build` bakes the weights in (EMBEDDING_MODEL_DOWNLOAD=1); set EMBEDDING_PROVIDER=fastembed in .env to use them.

# quality (run before every commit)
uv run ruff check . --fix && uv run ruff format .
uv run mypy app
uv run pytest -q --cov=app

# web app (Node 24, in frontend/): npm ci, npm run lint, npm run typecheck, npm test,
# npm run build && npm run e2e. After an API change: `uv run python -m scripts.export_openapi`,
# then `npm run gen:api` in frontend/ (see frontend/README.md).

# migrations
uv run alembic revision --autogenerate -m "describe change"
uv run alembic upgrade head

# manual extraction smoke test (scripts/try_extraction.py: run by hand, never by CI or app code).
# Reads jobs from DATABASE_URL, read-only (the connection refuses writes); writes nothing.
uv run python -m scripts.try_extraction                      # rules only, no network (default)
uv run python -m scripts.try_extraction --source-id <uuid> --limit 100
# A real provider call needs BOTH flags. N is mandatory and capped at 10 in the script. The run
# lists the job ids and sizes and asks for confirmation (--yes skips the question), stops at the
# budget or on the first 429 or rejected request (never retries), sends only posts that need a
# request and pass the length gate (emails/phones masked), and saves a run record without post
# text or key under .local/ (git-ignored). Needs LLM_PROVIDER, LLM_MODEL_EXTRACTION and
# GEMINI_API_KEY in .env; it turns the kill switch on for that process only, never in .env.
uv run python -m scripts.try_extraction --allow-provider --max-requests 3
# Accuracy evaluation (section 6, "Extraction accuracy evaluation" has the pass rule). Label first,
# blind: N=30 posts (--n) of ONE source with distinct text, a fixed --seed gives the same pick again.
# It never shows what the system extracted, reads the database read-only (same guard as above) and
# saves .local/eval/labels.json after every post, so you can /quit and run it again to resume.
# Conventions are printed in the script's header: blank = the post does not say; a single salary
# amount is min = max; list every technology the post names.
uv run python -m scripts.eval_label --source-name "My Feed" --n 30 --seed 1
# Optional one-off fix of the labels from the post text alone (title/company from the headline,
# seniority, salary, stack). Reads only each post's id and text (read-only, same guard), never an
# extraction, no provider request. Copies the file to labels.clean-v1.json first (never overwritten),
# prints every change and asks "Write these changes? [y/N]" before writing.
# --dry-run prints the same table and writes nothing (no backup, no question). Optional per-post
# overrides in .local/eval/label_overrides.json (git-ignored, keyed by the post's position: title,
# company, stack, seniority, or "keep": [fields] to leave a field as labelled) win over the rules.
uv run python -m scripts.eval_fix_labels
# Then score: the stored extraction and the rules recomputed offline, against your labels. It reads
# the database, makes ZERO provider requests (it refuses --allow-provider and builds no client) and
# writes a run record without post text or labels under .local/eval/runs/.
uv run python -m scripts.try_extraction --eval .local/eval/labels.json
# Second pass over the labels (rules in the script's docstring and in section 6). Same read-only
# guard, id and text only, no provider request. --dry-run prints the change table and writes nothing;
# without it the script shows the table, asks "Write these changes? [y/N]", copies the labels to
# labels.pass1.json (never overwritten) and then writes. Score the first-pass labels first.
uv run python -m scripts.eval_complete_labels --dry-run
# One-off after a rules version change: reset old rules-only rows (never rows the model touched) so
# the extraction sweep recomputes them. It refuses to write without --confirm-backup-taken (its
# --help shows the pg_dump commands and says to check the file size), only touches a local database
# named jobradar, resets in batches (logged) and leaves extraction_retries alone. --dry-run prints
# counts only and needs no flag. Beat and a worker must run for the sweep to recompute the rows.
uv run python -m scripts.recompute_extractions --dry-run
# Choose the similarity floor and ceiling for scoring (docs/MATCHING.md, section 2): the P50 and P99 of the cosine of random
# pairs of stored jobs, no relevance judgement; read-only database connection, no provider request; it also reports where the
# invented Alex CV falls against the same jobs (needs the real model: EMBEDDING_PROVIDER=fastembed, so run it in the Docker
# image) and exits 2 if the whole distribution is below the floor. A statement, never used to tune.
uv run python -m scripts.calibrate_similarity --no-cv
# Demo account: ONE command loads about 20 invented posts (tests/fixtures/demo/demo_jobs.json, fictional companies,
# example.com addresses only) into a demo user, runs the extraction rules on them and tracks seven of them on the board. No provider request, no network;
# embeddings and scores come from the running stack. It prints a random password ONCE; `--demo-password` gives the
# fixed public one (throwaway local database only); `--reset` deletes only the demo user. It refuses ENV=production,
# a database not named jobradar and a remote host. Walkthrough: docs/API_EXAMPLES.md (PowerShell).
uv run python -m scripts.seed_demo
# One account by hand (for REGISTRATION_ENABLED=false). Creates it with a random password printed ONCE, or
# --delete removes it and all it owns after you type the email back (--yes skips that). Local database named
# jobradar only; with ENV=production it refuses unless --allow-production (which also allows a non-local host).
uv run python -m scripts.create_user someone@example.com
# Connectivity ping: ONE real request with fixed text (no database, no stored post) to check the key,
# endpoint and request shape. It shows the body field names and asks for confirmation. Levels:
# 1 = model + input + generation_config; 2 = + system_instruction + store=false; 3 = + the JSON-schema
# response_format with the real prompt and a fictional job post. Use the lowest level first.
uv run python -m scripts.try_extraction --ping --ping-level 1 --allow-provider
# Every script opens its engine in scripts/db_guard.py (a test checks it): `localhost` is replaced
# by 127.0.0.1, because a port published on IPv4 only can leave a ::1 attempt hanging, and a
# connection attempt gives up after 10 s.
# The script prints the database it reads (host:port/name, never the password) and refuses any
# database not named `jobradar` or without a `jobs` table (so never the test database).
# The Compose db publishes no port. To reach it from the host, create a LOCAL, git-ignored
# docker-compose.override.yml (a pre-commit hook rejects it even with `git add -f`):
#   services:
#     db:
#       ports: ["127.0.0.1:5434:5432"]
# then `docker compose up -d db` recreates only the db service (data stays in its volume) and:
#   DATABASE_URL=postgresql+asyncpg://postgres:postgres@127.0.0.1:5434/jobradar
#   uv run python -m scripts.try_extraction
# Compose merges the override into every `docker compose` command, so delete the file to go back.
```

---

## 11. Environment variables (`.env.example`)

```
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/jobradar
# Tests use this and never DATABASE_URL; the database must be named jobradar_test or the run aborts.
TEST_DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/jobradar_test
# Only for `alembic`: a role that may change the schema, so DATABASE_URL can be one that may not
# (the production stack does this). Empty: migrations use DATABASE_URL.
MIGRATION_DATABASE_URL=
REDIS_URL=redis://localhost:6379/0
# In production the app refuses to start if SECRET_KEY is "change-me" or shorter than 32 chars, if
# DATABASE_URL uses an example password, or if CORS_ORIGINS holds "*" or anything not https, or
# if REGISTRATION_ENABLED is not set to true or false.
SECRET_KEY=change-me
ACCESS_TOKEN_EXPIRE_MINUTES=30
REFRESH_TOKEN_EXPIRE_DAYS=7
# Per client IP and auth endpoint. Rate limits are counted in Redis (in each process while it is down).
AUTH_RATE_LIMIT_ATTEMPTS=10
AUTH_RATE_LIMIT_WINDOW_SECONDS=60
# Failed sign-ins per account, from any address. Anyone who knows an email can use these up and
# block its sign-in for the window, so keep the number generous.
LOGIN_FAILURE_LIMIT_ATTEMPTS=30
LOGIN_FAILURE_LIMIT_WINDOW_SECONDS=900
# Only when a reverse proxy stands in front of the web app (docs/DEPLOYMENT.md): the secret (32 or
# more characters, no spaces) lets the web server tell the API each visitor's address, and the
# count is how many proxies add to X-Forwarded-For. Empty and 0: off.
PROXY_SHARED_SECRET=
TRUSTED_PROXY_COUNT=0
# Manual source syncs per user (each makes outbound HTTP requests).
SYNC_RATE_LIMIT_ATTEMPTS=10
SYNC_RATE_LIMIT_WINDOW_SECONDS=60
# How often beat syncs every active source (minimum 5, default 30).
INGEST_INTERVAL_MINUTES=30
# Tasks one Celery worker runs at once (1-16, default 2). docker compose passes it to
# `--concurrency`. Ignored by the solo pool (-P solo), which always runs one task at a time.
CELERY_WORKER_CONCURRENCY=2
# none = rules only (default, no network). gemini | fake (development only) | ollama (reserved).
LLM_PROVIDER=none
# Kill switch. Off by default; on requires a provider, a model and (for gemini) a key.
LLM_EXTRACTION_ENABLED=false
# No default: model names change, so look up a current one in the provider's docs. For Gemini
# both "gemini-3.8-flash" and "models/gemini-3.8-flash" work: the adapter sends the bare id.
LLM_MODEL_EXTRACTION=
# A free key from Google AI Studio. Leave billing off for that project. Never commit it.
GEMINI_API_KEY=
GEMINI_BASE_URL=https://generativelanguage.googleapis.com
# low | medium | high; empty leaves it out (the model's own default: medium on gemini-3.8-flash,
# which was too slow for one request). gemini-3.8-flash rejects "minimal", so it is not allowed.
GEMINI_THINKING_LEVEL=low
# One provider request (at most 25 s: a run makes at most 2 and must fit Celery's 60 s soft limit).
LLM_REQUEST_TIMEOUT_SECONDS=20
# Includes the model's thinking tokens: too small a value cuts the answer off.
LLM_MAX_OUTPUT_TOKENS=2048
# Characters of a post sent to a provider (longer posts keep their start and end).
LLM_MAX_INPUT_CHARS=12000
# A post shorter than this skips the provider and stays rules-only (0 = off). 500 comes from 55
# real posts: every headline-only stub was 172-268 characters, every real post at least 1,945.
LLM_MIN_POST_CHARS=500
# Budgets in provider REQUESTS, counted from the llm_usage table (rolling 24 hours per user and
# overall, and the last minute overall). Limits depend on the model and on your project: read your
# real ones in the provider's console and change these deliberately. For reference,
# gemini-3.5-flash-lite showed 15 per minute and 500 per day on the free tier; these defaults stay
# well below that. (The give-up setting below is used by the extraction sweep.)
LLM_DAILY_REQUEST_CAP_PER_USER=100
LLM_DAILY_REQUEST_CAP_GLOBAL=150
LLM_REQUESTS_PER_MINUTE=5
# A job still waiting for the LLM after this many days keeps its rules data and is skipped.
LLM_ENRICHMENT_GIVE_UP_DAYS=7
# CV upload: caps per upload (bytes, PDF pages checked before any text is read, characters kept),
# the hard time limit for the PDF-reading process (it is killed after this many seconds), and
# uploads per user per window.
CV_MAX_FILE_BYTES=2097152
CV_MAX_PAGES=10
CV_MAX_CHARS=30000
CV_PDF_TIMEOUT_SECONDS=10
CV_PDF_MEMORY_LIMIT_MB=512
CV_RATE_LIMIT_ATTEMPTS=5
CV_RATE_LIMIT_WINDOW_SECONDS=60
# none (default) | fastembed | fake (dev only). The weights are in the image; nothing is downloaded at runtime.
EMBEDDING_PROVIDER=none
EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
# 40-character Hugging Face commit; equal to the Dockerfile's EMBEDDING_MODEL_REVISION. Stored as model@revision.
EMBEDDING_MODEL_REVISION=aa8f8b060edb00e03bfdd08813a2949946c8ba55
EMBEDDING_CACHE_DIR=/models
# Job scoring (docs/MATCHING.md). The weights must add up to 1. The floor and the ceiling are the P50 and P99 of the cosine
# similarity of random pairs of stored jobs (scripts/calibrate_similarity.py); changing any of these re-scores every match.
MATCH_WEIGHT_SKILLS=0.6
MATCH_WEIGHT_EMBEDDING=0.4
MATCH_SIMILARITY_FLOOR=0.715
MATCH_SIMILARITY_CEILING=0.86
MATCH_FAILED_FILTER_CAP=30
MATCH_CANDIDATES=200
# Email (docs/PRODUCTION_SERVER.md, "Email"). none sends nothing; smtp; console (development only).
EMAIL_PROVIDER=none
EMAIL_FROM=
PUBLIC_APP_URL=
SMTP_HOST=
SMTP_PORT=587
SMTP_USERNAME=
SMTP_PASSWORD=
SMTP_TLS=starttls
SMTP_TIMEOUT_SECONDS=10
EMAIL_DAILY_CAP=200
# Account emails to ONE address per window; over it 429, the same for any address.
EMAIL_REQUEST_LIMIT_ATTEMPTS=3
EMAIL_REQUEST_LIMIT_WINDOW_SECONDS=3600
TELEGRAM_API_ID=
TELEGRAM_API_HASH=
TELEGRAM_SESSION_PATH=./.sessions/telegram
CORS_ORIGINS=http://localhost:3000
# Whether anyone can create an account. Blank: open, except with ENV=production, which refuses to
# start until you write true or false. The web app reads the same value (docker-compose passes it).
REGISTRATION_ENABLED=
ENV=development
```

Never commit `.env` or Telegram session files. Keep them in `.gitignore`.

---

## 12. Git workflow

- Branch per feature: `feat/…`, `fix/…`, `chore/…`. Never commit straight to `main`.
- **Conventional Commits:** `feat: add rss ingestion`, `fix: dedupe telegram posts`, `test: cover scoring edge cases`.
- Small, focused commits. Each commit should pass lint and tests.
- CI (GitHub Actions) runs ruff, mypy and pytest with a Postgres service. Build must be green before merge.

---

## 13. How Claude should work in this repo

1. **Plan first.** For any non-trivial task, propose a short plan (files to touch, approach, risks) and wait for approval before writing code.
2. **One feature per session.** Don't refactor unrelated code or add unrequested features.
3. **Show the reasoning for non-obvious choices** in a brief comment or in the PR summary, and explain new Python concepts in 1-2 lines.
4. **Write tests with the feature**, then run `ruff`, `mypy` and `pytest` and report the results.
5. **Ask before** adding a new dependency, changing the DB schema, or altering the public API shape.
6. **Migrations:** after changing models, generate an Alembic migration and review the SQL; never edit applied migrations.
7. **Security:** never log secrets or full CV text; validate all input; use parameterized queries only; rate-limit auth endpoints. **Never send a CV or other personal data to a hosted free-tier LLM provider** (section 7).
8. **Keep diffs small and readable** so the owner can review every line.
9. When finishing a task, summarize: what changed, how to run it, what's tested, what's next.

---

## 14. Build phases (roadmap)

| Phase | Scope | Done when |
|---|---|---|
| 1 | Skeleton: FastAPI app, config, Postgres models, Alembic, Docker Compose, health endpoint, CI | `docker compose up` works; CI green |
| 2 | Auth + sources CRUD + ingestion (RSS first, then Telegram) with dedupe | Jobs appear in DB from a live source |
| 3 | Rules-first extraction with an optional free-tier LLM pass, validation, request budgets and fixtures | Pipeline proven with fake providers in tests; accuracy on a labeled sample (≥ 90% target) measured with the manual `--eval` script, since CI never calls a provider |
| 4 | CV upload/parsing, embeddings, pgvector matching and scoring with reasons | Ranked job list per user |
| 5 | Application tracker (status pipeline + events), its kanban board in the dashboard, and email draft generator | Full lifecycle via API and the dashboard |
| 6 | Next.js dashboard: filters, score badges, CV page (the kanban board moved to Phase 5, which has the applications it shows) | Usable UI against the live API |
| 7 | Hardening: rate limits, caching, observability, demo GIF in the README, deploy | Public live demo |

**Deferred: Telegram ingestion.** It needs a Telegram API application and a user session, and the owner has only a personal account for now. The `SourceFetcher` interface and the `telegram` source type are in place so it can be added later without touching the rest of the pipeline. Phase 2 is otherwise complete.

**Current phase:** Phases 1 to 6 are complete (Telegram deferred); **Phase 7 (hardening and deployment) is in progress**: the hardening PRs A to C are merged; PR D1 (branch `feat/demo-and-registration`: the demo GIF, `REGISTRATION_ENABLED`, `scripts/create_user.py`, the API docs off in production, and `docker-compose.demo.yml` for showing the dashboard over a tunnel the owner opens by hand, see `docs/DEMO_TUNNEL.md`) is merged (PR #60); D2 (branch `feat/production-compose`: `docker-compose.prod.yml` with Caddy, `HSTS_MAX_AGE_SECONDS`, encrypted backup/restore/health scripts in `deploy/`, and `docs/PRODUCTION_SERVER.md`) is merged (PR #61), tried on a development machine only: nothing is deployed, no real certificate was issued, the Arm image was not built, and the terms of any free hosting offer were not checked. The dashboard redesign (branch `feat/web-warm-ui`: the warm theme, shared pieces in `frontend/src/components/ui/`, visual only, no API change; see `frontend/README.md`, "Look and feel") is merged (PR #62). Phase 5 was built in 3 PRs: `feat/applications-api` (the tables and `/api/v1/applications`, see "Applications"), `feat/email-drafts` (the template draft endpoint, see "Email drafts") and `feat/web-applications` (the board, see "The board in the dashboard"). Phase 6, the dashboard (`frontend/`), runs as the Compose service `web`. To settle before deployment (Phase 7): the shared token refresh works with one web process only. Phase 4 — CV, embeddings and matching (no LLM is used on a CV) — was built in 6 PRs: (1) `feat/cv-storage`: CV upload (`PUT/GET/DELETE /api/v1/cv`, PDF or plain text as the raw request body, PDFs read in a killable subprocess), the privacy tests; (2) `feat/cv-skills-preferences`: CV skills (extracted, then editable), suggestions, job preferences (built, see "CV skills, suggestions and job preferences"); (3) `feat/embeddings`: embeddings with fastembed and pgvector, the `worker-embed` service, a memory gate (built, see "Embeddings"); (4) `feat/job-scoring`: the 0-100 score, hard filters, the explanation and the `job_matches` table (built, see "Job scoring"); (5) `feat/match-api-cache`: the `match_status` table, the scoring task and sweep, the triggers and the match endpoints (built, see "Keeping matches fresh"); (6) evaluation and demo, in two parts: part 1 `feat/matching-eval-demo` (built and merged: the protocol fixed first, the blind labelling tools, the results in `docs/MATCHING.md` sections 10 to 12, verdict FAIL against the pass rule, no re-tuning) and part 2 `feat/readme-demo` (the recruiter README with its Results section, the PowerShell walkthrough in `docs/API_EXAMPLES.md`, `scripts/seed_demo.py` with 20 invented posts in `tests/fixtures/demo/`, and the screenshot checklist in `docs/demo/`; a test keeps the README's headline numbers equal to `docs/ACCURACY.md` and `docs/MATCHING.md`). Phase 3 (below) is finished and merged.

**Phase 3 summary:** rules-first extraction. Done: rules, merge, schema, provider-agnostic client with the Gemini adapter, the manual `scripts/try_extraction.py` (its `--ping` levels 1-3 were run against the real Gemini API by the owner with gemini-3.5-flash-lite, level 3 validated against `JobExtraction`). The DB state (extraction columns, `llm_usage`, migration), the service's rules phase (hash reuse, compare-and-set writes), the model path (request budgets, throttle, reservation rows, shared cooldown, validation retry, stack grounding), the Celery task `extract_job`, the post-ingest hook, the extraction sweep and `POST /jobs/{id}/extract` are built and tested with fakes only; the kill switch is off, so no real provider has been asked by the pipeline. The accuracy evaluation tooling is built (`scripts/eval_label.py` to label blind, `try_extraction.py --eval` to score, the pass rule in section 6); 30 posts have been labelled and scored (numbers and run records in `docs/ACCURACY.md`): the 90% target was not met, and `rules_v2` came out of the diagnosis of that run. `scripts/recompute_extractions.py` resets old rules-only rows so the sweep redoes them, and `scripts/eval_complete_labels.py` completes the labels in a second pass. Open items: (1) one row of `docs/ACCURACY.md` is still unfilled (stored extraction, first-pass labels, after the `rules_v2` recompute); (2) the owner decides whether to turn the model on (the kill switch, a `.env` edit) and, if so, compares it with rules only on fresh labels. Also optional: a read-only change to hide `not_a_job` in `GET /jobs`. The Ollama adapter comes on request.

---

## 15. Definition of done

- [ ] Feature works end to end and is covered by tests
- [ ] `ruff`, `mypy`, `pytest` all pass locally and in CI
- [ ] Migration included (if the schema changed) and reviewed
- [ ] Docs updated (README / docstrings / this file if conventions changed)
- [ ] No secrets, debug prints or commented-out code
- [ ] Owner can explain how it works
