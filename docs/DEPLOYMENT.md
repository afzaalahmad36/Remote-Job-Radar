# Deployment checklist

Work through this before the first deploy of a new environment, and again when a migration adds a
requirement (this file grows with the project). Items that are already automatic in
`docker compose` say so; the point of the list is what is **not** automatic on another host.

## 1. Database (PostgreSQL 16 with pgvector)

- [ ] **Roles.** The production stack (`docker-compose.prod.yml`) runs the application as a role
      that may only read and write rows, and migrations as a separate owner role; see
      `docs/PRODUCTION_SERVER.md`, "Database roles". On any other host, make the same split with
      `deploy/postgres/roles.sql` and `grants.sql`, and set `MIGRATION_DATABASE_URL` for
      `alembic` (it falls back to `DATABASE_URL`). The `vector` extension must then be created by
      an administrator first (below), because the owner role may not.
- [ ] **The role that runs migrations can create the `vector` extension.** Migration
      `c3d1a7e95b20` runs `CREATE EXTENSION IF NOT EXISTS vector`. pgvector is **not** a
      "trusted" extension, so an ordinary role fails with
      `permission denied to create extension "vector"` and the migration (and with it the API
      container's start) stops. Either run the migrations as a superuser (local Compose and CI do:
      the `postgres` user), or have an administrator run this once on the target database, before
      the first migration:

      ```sql
      CREATE EXTENSION IF NOT EXISTS vector;
      ```

      Managed Postgres services differ in who may do this and in which pgvector version they
      ship, so check on the real instance rather than assuming:

      ```sql
      SELECT name, default_version, installed_version FROM pg_available_extensions WHERE name = 'vector';
      ```

      Expect a row (it is tested against pgvector 0.8.7 in `pgvector/pgvector:pg16`). No row means
      the host does not ship pgvector and this application cannot run there.
- [ ] After restoring a `pg_dump` backup into a fresh database, create the extension first (a
      plain dump of the tables does not create it).
- [ ] A downgrade past `c3d1a7e95b20` runs `DROP EXTENSION IF EXISTS vector`. Do not downgrade a
      database that other applications share.

### Backups

- [ ] **A backup is personal data.** It holds the CV text (`cvs`), the preference notes
      (`job_preferences.notes`), the details for job forms (`application_profiles`: name, email,
      phone, links, stored as written), the application notes and email drafts (`applications.notes`,
      `applications.email_draft`, which are not masked and can name other people), the copy each
      application keeps of its job (`applications.job_apply_email` is a third party's email
      address, and stays after the job and its feed are deleted), account emails and password
      hashes.
- [ ] Keep it **outside the repository**, readable only by you, and encrypted if it leaves the
      machine. Git ignores `*.dump` and `jobradar-*.sql` and the pre-commit hook rejects them, but
      a dump saved under another name is not caught.
- [ ] Deleting a CV or an application does **not** remove it from older backups. Decide how long
      backups are kept, and delete them after that.
- [ ] With the local Compose stack (the same commands work in PowerShell and bash):

      ```
      docker compose exec -T db pg_dump -U postgres -Fc -f /tmp/jobradar.dump jobradar
      docker compose cp db:/tmp/jobradar.dump "$HOME/jobradar-backup.dump"
      docker compose exec -T db rm /tmp/jobradar.dump
      ```

      Check the size of the file before relying on it.

- [ ] **Output of a failed migration is personal data too.** The application's logs never contain
      an exception's message, but a migration that fails prints Python's own traceback, which can
      quote a row. Treat that output like a backup.
- [ ] **Postgres keeps its own log**, which by default records failing statements and their
      `DETAIL` lines. The application cannot control it: restrict who can read it.

### Health

- [ ] `GET /api/v1/health` is **liveness**: the process answers. Restart on this one only (the
      Compose health check uses it).
- [ ] `GET /api/v1/health/ready` is **readiness**: 200, or 503 with `checks` saying whether the
      database or Redis does not answer (2 seconds each; the first call after the database freezes
      can take about 4, so give the probe at least 5). Point monitoring or a load balancer here.
      Restarting the API does not fix either. It needs no login and each call costs one query and
      one PING, so limit it at the proxy if it is public.

### API docs

- [ ] With `ENV=production` the API does not serve `/docs`, `/redoc` or `/openapi.json` (404), and
      the web app has no such page, so a visitor cannot list every route. Read the schema from
      `frontend/openapi.json` in the repository, or run the API with `ENV=development` on your
      own machine.

### Logs

- [ ] One JSON object per line on stdout. Every API response has an `X-Request-ID` header, and the
      lines of that request carry the same `request_id`: ask for it when someone reports a failure.
      A proxy in front should pass the header on. Lines written by tasks have no ID.

- [ ] Alert on the log message `has failed` from `app.tasks.sweep_watch`: a sweep has failed three
      runs in a row. Silence is not proof of health: watch that `beat` and the workers are up too.

## 2. Secrets and configuration

- [ ] `ENV=production`, and a `SECRET_KEY` of at least 32 random characters (the app refuses to
      start otherwise).
- [ ] `LLM_PROVIDER=fake` and `EMBEDDING_PROVIDER=fake` are refused in production (by design).
- [ ] `DATABASE_URL` has a password of your own. With `ENV=production` the app refuses the example
      ones (`postgres`, `change-me`), so the stock `docker-compose.yml`, which sets `postgres`,
      does not start in production.
- [ ] `CORS_ORIGINS` is empty (the dashboard needs none) or lists exact `https://` origins. In
      production the app refuses `*` and anything not https.
- [ ] `REGISTRATION_ENABLED` is `true` or `false` (production refuses to start without a choice).
      `false` closes sign-up: `POST /api/v1/auth/register` answers 403 `registration_closed`, the
      same for every request, so it cannot be used to find out which emails have accounts. The
      web app needs the same value (docker-compose passes it to both; with another setup, set it
      on the web server too, or its sign-up page stays visible although the API refuses). Accounts
      are then made by the owner with `scripts/create_user.py` (next item).
- [ ] **Accounts by hand:** `python -m scripts.create_user someone@example.com` creates the account
      with a random password, printed once (only its hash is stored). `--delete` removes the account
      and everything it owns after you type the email back (`--yes` skips the question). With
      `ENV=production` the script refuses to run unless you pass `--allow-production`, which also
      lets it write to a database that is not on this machine: run it inside the server's own
      container, next to the database. It still refuses any database not named `jobradar`. The
      password appears on that terminal once: do not run it somewhere that records the screen or
      the shell output, and send it to the person by a channel you trust.
- [ ] `.env` is never committed. `LLM_EXTRACTION_ENABLED` stays `false` until you mean to ask a
      provider (a deliberate edit).

## 3. Embeddings (the `worker-embed` service)

- [ ] **Build the deployed image with the model baked in:**
      `docker build --build-arg EMBEDDING_MODEL_DOWNLOAD=1 .` (Compose does this by default). The
      CI image is built with `0` and cannot embed: never deploy it for `EMBEDDING_PROVIDER=fastembed`.
- [ ] `EMBEDDING_MODEL_REVISION` is the same commit hash as the Dockerfile's
      `EMBEDDING_MODEL_REVISION` (a test checks the defaults agree). Changing the model or the
      revision re-embeds everything: the sweep does it gradually, because each vector stores
      `model@revision` and a vector from another one counts as stale.
- [ ] A model with a different vector length needs a new migration (`vector(384)` is fixed).
- [ ] `worker-embed` runs **one** task at a time (`--concurrency=1`) and is given about 512 MB. The
      memory it needs was measured at about 330 MB; see the PR for the numbers.
- [ ] `worker-embed` has **no route to the internet**: in Compose it is on an `internal: true`
      network with only the database and Redis. On another platform, give it the same property
      (no outbound access); it needs none, because the weights are in the image and
      `HF_HUB_OFFLINE=1`.
- [ ] The main worker is started with `--queues=celery` and `worker-embed` with `--queues=embed`.
      Only `worker-embed` reads the `embed` queue; if no `worker-embed` runs, embedding tasks wait
      in Redis (nothing is lost, nothing is embedded).
- [ ] Exactly one `beat`.

## 4. Process limits (known, documented)

- [ ] Rate limits are counted in Redis, shared by all API processes. While Redis is unavailable each
      process counts by itself (N processes allow N times as much) and logs `Rate limits are counted
      in this process only`. The keys hold client addresses and user ids until the window ends.
- [ ] Failed sign-ins are also limited per account (`LOGIN_FAILURE_LIMIT_*`, 30 in 15 minutes).
      Someone who knows an email can block its sign-in for that long. To lift it early, delete the
      `ratelimit:login-account:*` keys in Redis (that lifts it for every account).
- [ ] The 2-PDF slot limit lives in the API process: with N processes, up to 2N PDFs are read at once.
- [ ] PDF reading memory cap (`CV_PDF_MEMORY_LIMIT_MB`) is enforced on Linux only.

## Showing the dashboard over a tunnel (not hosting)

For a short demo from your own machine, `docker-compose.demo.yml` and [DEMO_TUNNEL.md](DEMO_TUNNEL.md) run a second copy of the stack as `ENV=production` with sign-up closed and no model, and publish only the dashboard. It is not a deployment: it ends when you close the tunnel and delete the stack.

## Production server (not deployed)

`docker-compose.prod.yml`, `deploy/caddy/Caddyfile` and `.env.prod.example` describe the stack for
one Linux server (Caddy for https, every secret required, Redis with a password, memory limits from
measurements). `deploy/` also holds the encrypted backup, restore and health-check scripts.
The runbook is [PRODUCTION_SERVER.md](PRODUCTION_SERVER.md). **Not deployed; the Arm image was not
built; no real certificate was issued; the terms of any free hosting offer were not checked.**

## 5. Web app (`frontend/`)

- [ ] `APP_ORIGIN` is the one public `https://` address (Compose sets the local one). It decides
      which requests may change anything, and https turns on `Secure` cookies.
- [ ] `API_INTERNAL_URL` reaches the API over a private network. Never give the web app the API's
      `SECRET_KEY` or provider keys.
- [ ] **One web server process only**: the shared token refresh lives in its memory. Not suitable
      for serverless hosting as it is.
- [ ] With an https `APP_ORIGIN`, pages send `Strict-Transport-Security` (no subdomains, no
      preload) for `HSTS_MAX_AGE_SECONDS`, **300 seconds (5 minutes) when unset**. A browser that
      has seen it refuses plain http for that host for that long and cannot be told to forget it
      sooner, so a new deployment starts short: if https turns out broken, the lock-out ends in
      minutes. After https has worked for a while, **including a certificate renewal**, raise it
      (31536000, one year, is the most allowed). `0` makes browsers forget the rule. The proxy in
      front should redirect http to https: the app does not.
- [ ] **Behind a reverse proxy**, set `PROXY_SHARED_SECRET` (the same random value for the API and
      the web app, for example `python -c "import secrets; print(secrets.token_urlsafe(32))"`)
      and `TRUSTED_PROXY_COUNT` (web only). Without them all web users share the web server's
      address, and so one auth rate limit.
      - The count is the number of proxies that **append** to `X-Forwarded-For`, usually 1. Set it
        only if the web app cannot be reached around them, or a visitor can choose their address.
      - Check it after deploying: sign in from two networks and look at the keys
        `ratelimit:/api/v1/auth/login:*` in Redis. They must show the visitors' own public
        addresses. A wrong secret or count raises no error; the limit is just shared again.
      - Limits are per address: a visitor with a whole IPv6 range has many.
