# Production server runbook

> **Status: not deployed.** Everything here was written and tried on a development machine.
> **A real certificate was never issued**: Caddy was only run with its own test certificate for
> `localhost`. No server was created, and the Arm image was not built. Treat the steps as a
> checked draft, not a record of a live system.
> What was and was not tried is listed in [the last section](#what-was-and-was-not-tried).

This is the runbook for one Linux server that runs `docker-compose.prod.yml` behind Caddy. The
settings live in `.env.prod` (from `.env.prod.example`); the scripts are in `deploy/`.
`docs/DEPLOYMENT.md` is the shorter checklist of what the application itself needs.

Commands assume you are in the folder that holds `docker-compose.prod.yml`, and a shell alias:

```bash
alias prod='docker compose -f docker-compose.prod.yml --env-file .env.prod'
```

## What size of server

Peaks measured on a development machine with the production file (a sign-in, a 10-page PDF upload
near the limits, 20 matches scored, six pages loaded in parallel). Each is that container's own
peak, taken from its cgroup (page cache included), not one moment's total:

| Service | Peak | Limit in the file |
|---|---|---|
| db | 159 MiB | 512 MB |
| redis | 42 MiB | 128 MB |
| api | 241 MiB | 640 MB |
| worker | 234 MiB | 512 MB |
| beat | 85 MiB | 256 MB |
| worker-embed | 461 MiB | 640 MB |
| web | 314 MiB | 512 MB |
| caddy | 36 MiB | 128 MB |

The peaks add up to about 1.6 GiB (about 1.1 GiB without `worker-embed`). The limits add up to
about 3.3 GiB, which is a ceiling, not a need.

- **Minimum: 2 GiB of RAM** (and 1 GiB of swap, as a cushion), 2 vCPU, 20 GB of disk (the images
  are well over 1 GB together, the logs are capped at 30 MB per container, and the database grows
  with the posts). It will run, with little left over, and the embedding model is the first thing to be
  restarted when memory is short.
- **Comfortable: 4 GiB.** Choose this if the database holds more than a few thousand posts.
- The database peak was measured with about 100 posts. It grows with the data and with the cache
  Postgres uses; look at `docker stats` after a month.
- Not measured: a long run, many users at once, a database of real size.

## Building the server

Written for any Linux server with Docker. It was **not** done on a real one.

1. **Choose the machine.** Debian 12 or Ubuntu 24.04 LTS, 2 GiB or more (above). **x86 and Arm
   (arm64) are both meant to work, and neither was tried.** The Python wheels the image needs
   (onnxruntime, numpy, Pillow, tokenizers) are listed for `linux/arm64` in `uv.lock`, and the
   base images (pgvector, Redis, Caddy, Node) are published for both, but the Arm image was never
   built and an Arm server was never started; build it once on the server and read the output.
   Free Arm servers exist at some cloud providers; their terms, limits and whether the free tier
   is still offered were **not checked**. Read them yourself, and note that a free machine can
   still be reclaimed.
2. **A name for the server.** HTTPS needs a DNS name, not an IP address. Either a domain you buy
   (a few dollars a year) or a free subdomain from a dynamic-DNS provider (check its terms).
   Make an `A` record (and an `AAAA` one for IPv6) for the name that points at the server's address.
   This name is `SITE_ADDRESS`. Without a name that resolves to the server, Caddy cannot get a
   certificate, and the stack only works on `localhost`.
3. **Open the ports.** In the provider's firewall allow `22` (SSH, ideally from your address only),
   `80` and `443` (TCP). **Port 80 must stay open**: Let's Encrypt asks for it, and Caddy answers
   it and redirects the rest to https. Nothing else is published (a test checks that).
4. **Harden the host** (first, before the stack):
   - Make a normal user, add your **public SSH key**, then turn off password login and root login
     (`PasswordAuthentication no`, `PermitRootLogin no` in `/etc/ssh/sshd_config`, then reload
     `ssh`). Check a second login works before you close the first one.
   - Turn on the firewall as well (`ufw allow 22,80,443/tcp`, `ufw enable`), but know that
     **Docker's published ports bypass ufw**, so ufw is not what keeps the database private. What
     does is that the Compose file publishes no other port. Check with `ss -tlnp`.
   - Install updates automatically (`unattended-upgrades` on Debian and Ubuntu) and reboot when the
     kernel asks. The containers restart by themselves (`restart: unless-stopped`).
   - Membership of the `docker` group is the same as root on that machine: only your own user.
5. **Install Docker** from Docker's own repository (the Compose plugin comes with it), then copy
   the project: `git clone` the repository into `/srv/jobradar`.
6. **Settings:** `cp .env.prod.example .env.prod`, `chmod 600 .env.prod`, and replace every
   `REPLACE_ME`. Make each secret with `python3 -c "import secrets; print(secrets.token_hex(24))"`
   (letters and digits only, the two passwords end up inside addresses). Keep
   `REGISTRATION_ENABLED=false` unless you want anyone to sign up. Leave
   `HSTS_MAX_AGE_SECONDS=300`. The app refuses to start with a weak or example value.
7. **Start:** `prod up --build -d` (the first build downloads the model weights into the image and
   takes several minutes). Then `prod ps` should show every service healthy, and
   `curl -I https://YOUR-NAME/` should answer from the web app with a real certificate. If it does
   not, `prod logs caddy` says why (usually DNS has not spread yet, or port 80 is closed). **Do not
   keep retrying for hours**: Let's Encrypt limits failed attempts, and a blocked name has to wait.
8. **The first account.** With sign-up closed, make it by hand, inside the running API
   container (next to the database):

   ```bash
   prod exec api python -m scripts.create_user you@example.com --allow-production
   ```

   It prints a random password once. (The image holds the `scripts/` folder. Only `--help` was run,
   with the folder mounted into a development image; the command was not run against the
   production stack.)
9. **Only now raise HSTS.** Once the site has worked over https for a while, including one
   certificate renewal (Caddy renews about 30 days before the end of the 90), set
   `HSTS_MAX_AGE_SECONDS=31536000` in `.env.prod` and `prod up -d web`. A browser that has seen a
   long value refuses plain http to that name for that long, so a mistake costs more the longer
   the number. `0` makes browsers forget it.
10. **Backups and monitoring** (the next sections), before anyone relies on the server.

## Updating and rolling back

```bash
cd /srv/jobradar
deploy/backup.sh --exclude-cv-data        # a fresh backup first (see "Backups")
git fetch && git checkout <tag or commit>
prod up --build -d                        # `migrate` runs the migrations, then the api starts
prod ps                                   # wait until everything is healthy
```

- **Rolling back the code** is `git checkout <earlier commit>` and `prod up --build -d`. A
  migration is **not** undone by that: a newer schema under older code can fail. If the update
  included a migration, the way back is to restore the backup made just before it (see
  "Restoring") into a fresh database and make it the live one (rename, below), not to run old code
  on new tables.
  Read the commit's migration before updating.
- Updating the base images (`pgvector`, `redis`, `caddy`) is `prod pull && prod up -d`. A new
  **major** Postgres version needs a dump and restore, not a pull.
- Look at `docker stats --no-stream` after an update, and at the three sweep lines in the logs.

## Backups

**A backup is personal data** (see "Backups" in `DEPLOYMENT.md`): account emails and password
hashes, the CV text, preference notes, application notes and email drafts. Plan for that from the
first day.

### How they are made

`deploy/backup.sh` runs `pg_dump` and pipes it straight into [age](https://age-encryption.org), so
the server's disk never holds a readable copy. It encrypts to **public** keys only. The matching
**private** key stays on your own computer, never on the server: whoever gets into the server can
still not read old backups, and the script refuses to run if it finds a private key in the
recipients file.

One-time setup:

1. On **your own computer** (not the server), install age and make a key:

   ```
   age-keygen -o jobradar-backup-key.txt
   ```

   It prints `Public key: age1...`. Keep `jobradar-backup-key.txt` in a password manager or on an
   offline drive, and keep a second copy somewhere else: **a lost key means every backup is
   unreadable.** Make a second key too and list both public keys, so either one restores.
2. On the server: `sudo apt install age` (the Debian and Ubuntu package; version 1.1.1 was the one
   tried), then put the public key(s), one per line, in a file only root can change:

   ```bash
   sudo install -d -m 755 /etc/jobradar
   echo "age1...yourpublickey" | sudo tee /etc/jobradar/backup-recipients.txt
   sudo install -d -o "$USER" -m 700 /var/backups/jobradar
   ```
3. Try it once by hand, then schedule it for the same user (`crontab -e`), every night:

   ```
   30 2 * * * cd /srv/jobradar && . /etc/jobradar/monitor.env && deploy/backup.sh --exclude-cv-data >> "$HOME/backup.log" 2>&1
   ```

   The log holds file names and sizes, no data. `monitor.env` is where `BACKUP_PING_URL` lives
   (see "Watching it").

Settings of the script (environment): `BACKUP_RECIPIENTS`, `BACKUP_DIR` (default
`/var/backups/jobradar`), `BACKUP_KEEP_DAYS` (default 7), `BACKUP_PING_URL`.

### The option without CV data: use it on any public instance

`deploy/backup.sh --exclude-cv-data` dumps the whole database **except the rows of the `cvs`
and `application_profiles` tables** (the tables themselves are kept, empty). A backup then never
holds a CV's text, the skills list, the CV's embedding, or the name, phone and links a user saved for
job forms. **Recommended for every instance other people can sign up to or be given an
account on.** What it costs: after a restore, every user has to upload their CV and enter their details for job forms again, and their
stored match scores stay until the next scoring run removes them. What it does **not** remove:
account emails and password hashes, preference notes, application notes and drafts (a draft a user
saved is signed with their name and links and may quote their projects), and the jobs.
If those matter as much, the dump has to be cut further; this script does not do that.

### Keeping personal data no longer than needed

- The server keeps `BACKUP_KEEP_DAYS` (default 7) days of encrypted files and deletes older ones.
- **Deleting an account or a CV does not remove it from existing backups.** It leaves each backup
  when that backup is deleted. So the longest anyone's data can outlive a deletion is the longest
  you keep any backup: 7 days on the server by default, plus however long your own computer keeps
  its copies (below). Say that to the people whose data you hold.

### Pulling the backups to your own computer

A backup that lives only on the server is lost with the server. Pull it **from your computer**
(your computer holds an SSH key into the server; the server holds no key into your computer).
The files are encrypted, so a copy on a laptop or an external drive is not readable without the
key. In PowerShell on Windows 10 or 11 (OpenSSH is built in), save as `pull-backups.ps1`:

```powershell
$server = "deploy@jobs.example.com"                 # the login you use for SSH
$target = "D:\jobradar-backups"                     # outside any synced or shared folder
New-Item -ItemType Directory -Force -Path $target | Out-Null
scp -i "$HOME\.ssh\jobradar_backup" "${server}:/var/backups/jobradar/*.dump.age" $target
if ($LASTEXITCODE -ne 0) { Write-Error "scp failed"; exit 1 }

# keep 30 days here, then delete (a deleted account stays in these files until then)
Get-ChildItem $target -Filter "jobradar-*.dump.age" |
  Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-30) } | Remove-Item

$newest = Get-ChildItem $target -Filter "jobradar-*.dump.age" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
$hours = if ($newest) { ((Get-Date) - $newest.LastWriteTime).TotalHours } else { [double]::PositiveInfinity }
if ($hours -gt 36) { Write-Error "newest backup is $([math]::Round($hours)) hours old"; exit 1 }
```

Schedule it daily with Task Scheduler (a few hours after the server's 02:30 backup), for example:

```powershell
schtasks /Create /SC DAILY /ST 05:00 /TN "Pull job radar backups" /TR "powershell -NoProfile -File C:\path\to\pull-backups.ps1"
```

(The freshness test at the end of the script was run against sample files; the `scp` line and the
scheduled task were **not** run, because there is no server.) A pull while the computer is off is
simply missed; the next one fetches everything still on the server, which is why the server keeps
7 days.

### A monthly check that backups arrive and can be restored

Once a month, on your computer, in this order:

- [ ] The newest file in `D:\jobradar-backups` is less than two days old, and its size is close to
      the one before (a sudden drop means something is wrong).
- [ ] The server's own monitoring (see "Watching it") has not reported a missed backup.
- [ ] **Restore it into a scratch database** with `deploy/restore.sh` (next section) and look at the
      row counts. A backup nobody has restored is a hope, not a backup.
- [ ] The key file is still where you think it is, and the second copy is too.

## Restoring

`deploy/restore.sh --identity KEY FILE` decrypts **on the machine where you run it** and streams
the plain dump into the `db` container of the Compose project in the current folder, into a
**new** database (default `jobradar_restored`; it refuses a name that exists, and removes the new
database again if the restore fails). It never touches the live `jobradar`. It prints the row counts
so you can compare them with what you expect.

```bash
deploy/restore.sh --identity ~/jobradar-backup-key.txt --into restore_test jobradar-20261207T023000Z.dump.age
```

To look at it, `prod exec db psql -U postgres -d restore_test`. Drop it afterwards:
`prod exec db psql -U postgres -c "drop database restore_test"`.

The script also hands the restored objects to the `jobradar_owner` role and applies
`deploy/postgres/grants.sql` (see "Database roles"), because grants belong to one database and a
restore creates everything as the superuser. The application roles may connect to the database
named **`jobradar` only**, so a copy restored under another name can be looked at as `postgres` but
the stack cannot run on it. To make a restored copy live, with the application stopped:

```bash
prod stop api worker worker-embed beat web
prod exec db psql -U postgres -c "alter database jobradar rename to jobradar_old" \
                              -c "alter database restore_test rename to jobradar"
prod up -d
```

Keep `jobradar_old` until you have looked, then drop it.

## Database roles

Three roles, so that a bug or a break-in in the application cannot become control of the database
(`deploy/postgres/`, set up when the database volume is first created):

| Role | Used by | May |
|---|---|---|
| `postgres` | you, inside the `db` container (`prod exec db psql -U postgres`, backups, restores) | everything, **only through the container's own socket**: `pg_hba.conf` rejects it over the network, so the `DB_PASSWORD` in `.env.prod` opens nothing from outside |
| `jobradar_owner` | the one-shot `migrate` service | own the schema and run the migrations; it cannot create extensions, roles or databases |
| `jobradar_app` | api, worker, worker-embed, beat | read and write rows. No `CREATE`, `DROP`, `TRUNCATE`, `COPY ... PROGRAM`, no roles; it cannot read or edit `alembic_version`; it connects to `jobradar` only |

- `.env.prod` is given to every app container as its `env_file`, so `docker-compose.prod.yml`
  empties `DB_PASSWORD`, `OWNER_DB_PASSWORD` and `APP_DB_PASSWORD` in each of them: a container
  holds only its own role's password, inside its `DATABASE_URL` (the `migrate` service also holds
  the owner's, in `MIGRATION_DATABASE_URL`). `SECRET_KEY` and the other secrets still reach every
  app container: a separate env file per service is future work.
- The roles, the `vector` extension and the `pg_hba.conf` lines are created **once**, by
  `deploy/postgres/init/10-roles.sh`, when the data folder is empty. Changing a password in
  `.env.prod` later does not change it in the database: run
  `prod exec db psql -U postgres -c "alter role jobradar_app password 'NEW'"` as well (the owner's
  likewise), then `prod up -d`.
- A new migration needs nothing extra: the owner creates the table and the default privileges in
  `grants.sql` give `jobradar_app` rows access to it at once. A migration that needs a superuser
  (a new extension) has to be run by hand as `postgres`, as the first one's `CREATE EXTENSION`
  was.
- A downgrade past the first embeddings migration would `DROP EXTENSION vector`, which only the
  superuser may do.
- **An existing database** (made before this setup) is not changed by `up`: the init script only
  runs on a new volume. To adopt the roles, run the two SQL files by hand with the passwords as
  psql variables (`psql -U postgres -d jobradar -v owner_pw=... -v app_pw=... -f
  /opt/jobradar-db/roles.sql`, skipping `CREATE EXTENSION` if it exists, then `-f
  /opt/jobradar-db/grants.sql`), add the `pg_hba.conf` lines from `10-roles.sh` in front of the
  existing ones, and reload (`select pg_reload_conf()`). Nothing is deployed yet, so this was not
  needed or tried.

### Recovering a server after a loss

1. On a new server, install Docker, copy the repository and your `.env.prod` there, start the stack
   once (the new data folder gets the roles, see "Database roles"), then
   `prod stop api worker worker-embed beat web`.
2. From your computer, decrypt locally and stream into the new server, so the private key and the
   plain dump never rest on it (`ssh` encrypts the stream):

   ```bash
   age -d -i jobradar-backup-key.txt jobradar-20261207T023000Z.dump.age |
     ssh deploy@new-server "cd /srv/jobradar && docker compose -f docker-compose.prod.yml --env-file .env.prod exec -T db sh -c 'psql -U postgres -c \"drop database jobradar\" -c \"create database jobradar\" && pg_restore -U postgres -d jobradar --exit-on-error --no-owner && psql -U postgres -d jobradar -v ON_ERROR_STOP=1 -q -f /opt/jobradar-db/grants.sql'"
   ```

3. `prod up -d`. `migrate` runs the migrations again; if the dump is older than the code, that
   brings the schema forward.
4. Sign in and look. With a dump made with `--exclude-cv-data`, every user's CV and details for job
   forms are gone and have to be entered again.

**Tried:** the `restore.sh` path, with a real age key, against a throwaway database (see "What
was and was not tried"). **Not tried:** the whole-server recovery above.

## Email

The app can send email through any SMTP server. With email on, sign-up needs a confirmed address
and a forgotten password can be reset by link. With it off (`EMAIL_PROVIDER=none`, the default)
nothing changes: sign-up makes a ready account at once, and "forgot password" answers 503
`email_unavailable`.

> **Deploy the current web app before you turn email on.** With email on, `POST /auth/register`
> answers **202** with no account in the body; a web app without the `/verify` and
> `/reset-password` pages expects the old 201, and the links in the emails lead nowhere. So: build
> and start this version, then set the provider and restart.

1. **Choose a provider.** Any service that gives you an SMTP host, a login and a way to send from
   your own domain: a transactional-email service, or your domain host's mail. Free plans exist but
   have a daily limit and terms of their own, so read the current ones yourself. This project does
   not pick one for you, and was **not** tried against any real provider.
2. **Set up the sending domain.** Mail from a domain that has no **SPF**, **DKIM** and **DMARC**
   records lands in spam or is refused. The provider's instructions give the DNS records to add;
   do this before relying on a reset email.
3. **Fill in `.env.prod`** (the commented block in `.env.prod.example`): `EMAIL_PROVIDER=smtp`,
   `EMAIL_FROM`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_TLS`.
   `PUBLIC_APP_URL` is set for you from `SITE_ADDRESS`: links in emails are built from it, never
   from a request's `Host` header, which a visitor controls.
   - `SMTP_TLS=starttls` with port 587, or `tls` with port 465. The certificate is checked. `none`
     (clear text) is refused in production, and so is `EMAIL_PROVIDER=console` (it writes every
     email, links included, to the log).
   - `SMTP_PASSWORD` is in `.env.prod`, which every app container receives (`env_file`), though only
     the worker sends. A separate env file per service is future work.
4. **Test it with one real email**, from inside the running stack:

   ```bash
   prod up -d
   prod exec api python -m scripts.send_test_email you@example.com
   ```

   It shows where it will send (never the password), asks, and sends a fixed text with no link. On
   failure it says which kind (`transient`: the server was unreachable or busy; `rejected`: it
   refused the recipient; `config`: it refused our login, From address or TLS) and what to check.
   Look in the spam folder too: if it is there, the DNS records of step 2 are missing.

**What happens with email on** (all under the usual per-visitor limit on `/auth/*`):

| Request | Answer | What is sent |
|---|---|---|
| `POST /auth/register` | **202** `{"status": "check_your_email"}`, the same for a new address and a taken one | new: a confirmation link; taken: a notice with no link |
| `POST /auth/verify` `{token}` | 204, or 400 `invalid_token` | nothing |
| `POST /auth/resend-verification` `{email}` | always 202 | a new link, only for an unconfirmed account (the older link stops working) |
| `POST /auth/forgot-password` `{email}` | always 202 | a reset link, for any account |
| `POST /auth/reset-password` `{token, new_password}` | 204, or 400 `invalid_token` | nothing |
| `POST /auth/login` | an unconfirmed account with the right password: 403 `email_not_verified` | nothing |

- **Links** work once. A confirmation link lasts 24 hours and a reset link 1 hour (fixed in code:
  they are what the email text says). Asking again stops the older link. A reset ends **every**
  session of the account, confirms the address too (it proves the mailbox), and stops every other
  open link.
- **A token is not in the database.** A link holds the id of a row and a signature made with a key
  derived from `SECRET_KEY`; the row has no token material, and the queue carries only the row's
  id. **Changing `SECRET_KEY` makes every link already sent invalid** (and signs everyone out).
- **Per address:** at most 3 emails an hour to one address (`EMAIL_REQUEST_LIMIT_ATTEMPTS` and
  `_WINDOW_SECONDS`), counting sign-up, resend and forgot together; over it, 429 `rate_limited`,
  the same for an address that has an account and one that has not. This stops a stranger from
  filling someone's inbox. **Accepted cost:** whoever knows an address can use the three up and
  delay that person's own reset for an hour.
- **Same answer, not the same speed.** Status and body never tell whether an address has an
  account. Timing is levelled for sign-up (the password is hashed on both paths); for resend and
  forgot the known-address path does one more database write, a few milliseconds, so a very careful
  measurer who also stays inside the two limits could still tell. Accepted, and not hidden.
- **If the queue or the mail provider is down,** the request still answers 202 (a log line says the
  email was not queued, never to whom); "resend" or "forgot" is the retry. A transient SMTP failure
  is retried 3 times (30 s, 60 s, 120 s); a refusal or a wrong setting is not. Over the daily cap
  the email is dropped.
- **Accounts made before email was switched on** count as confirmed (the migration), and so are
  accounts made by `scripts/create_user.py`, `scripts/seed_demo.py` and sign-up while email is off.
  If `ENV=production` and `REGISTRATION_ENABLED=true` with no email, anyone can still sign up with
  any address: that is the choice you made, as before.

**Limits.** At most `EMAIL_DAILY_CAP` emails a UTC day (200 by default), all kinds together, counted
in Redis. Over it, emails are dropped and one warning is logged. If Redis cannot be reached the cap
is skipped and the email is sent: a reset is what the user is waiting for.

**What is never written down.** Not the address, the text of an email, a link or the server's
answer: the log has the purpose, the kind of failure and the exception's type. Text that is not
plain ASCII is sent encoded, so an old mail relay cannot damage it.

## Watching it

Alerts are **log lines plus the readiness endpoint** (decision recorded in `DEPLOYMENT.md`); there
is no outside service built in. Two small scripts make those two reach you:

`deploy/health-check.sh`, run every 5 minutes by cron on the server, asks five things:

1. the API's readiness from inside its container (the API is not public, so it cannot be asked from
   outside);
2. the public sign-in page through the real name, certificate and Caddy;
3. **is background work running?** Beat sends `beat_heartbeat` every minute and a worker writes the
   Redis key `heartbeat:beat` (expiry 5 minutes). No key means beat is not scheduling or no worker
   is taking tasks (`app/tasks/heartbeat.py`);
4. whether the `api`, `worker`, `worker-embed` and `web` containers report **healthy**. Compose
   does not restart an unhealthy container, so without this a hung worker would go unnoticed;
5. **did ingestion run?** If any source is active, at least one must have been synced (or created)
   within two ingest intervals (`INGEST_INTERVAL_MINUTES`, read from `.env.prod`, default 30). One
   broken feed does not trip this; every feed failing, or ingestion not running, does.

If all pass it calls `HEALTH_PING_URL`; if not, it calls `HEALTH_PING_URL/fail` and writes one
error to the system log that lists every problem found, not only the first.

The ping goes to a **dead-man's-switch** service, which alerts you (by email, push or chat) when a
ping is missing or says `/fail`. That also covers the whole server being down, which a script on the
server cannot report. [healthchecks.io](https://healthchecks.io) is one with a free plan (read their
current limits and terms yourself); any service that accepts a plain GET works. The calls carry no
data, only your check's secret URL, so keep it out of the repository.

```
*/5 * * * * cd /srv/jobradar && . /etc/jobradar/monitor.env && deploy/health-check.sh
```

with, in `/etc/jobradar/monitor.env` (readable only by you):

```
export HEALTH_PING_URL=https://hc-ping.com/your-check-uuid
export BACKUP_PING_URL=https://hc-ping.com/your-other-check-uuid
```

Make **two** checks: one with a period of 5 minutes for health, one with a period of 1 day and a
grace time of a few hours for the nightly backup. Then a backup that stops arriving alerts you
within a day. Without an outside service: cron mails a job's output to `MAILTO` if the server has a
mail program set up, and `health-check.sh` writes its problem to stderr, so `MAILTO=you@example.com`
at the top of the crontab is enough, **once mail works from that server** (not set up here).

Not covered: a task that runs but does the wrong thing (the sweep line below is for failures), an
unhealthy `beat` container (it has no healthcheck; the heartbeat covers it), and the `embed` queue
(`worker-embed` is checked by its container health only). Restarting an unhealthy container is not
automated on purpose: an autoheal sidecar needs access to the Docker socket.

The other signal is the logs: an error line `Sweep <name> has failed 3 times in a row` means a
background sweep is broken (`docker compose logs worker | grep "has failed"`).

## Taking it down for good

Do these in order. Deleting a server's disk is the only step that makes the data really gone, and
backups are data.

1. `prod down -v` removes the containers, the **database volume** and the **certificate volume**.
2. `docker system prune -a --volumes` removes images and anything left (only if nothing else on
   that machine uses Docker).
3. Delete the backups: `rm -rf /var/backups/jobradar`, and on your computer `D:\jobradar-backups`.
   Keep the key only while any backup you mean to keep exists. Remove `/etc/jobradar` and
   `.env.prod`.
4. Delete the monitoring checks, and remove the DNS record (or the free subdomain), so the name
   cannot point at a machine that someone else gets later.
5. In the hosting provider's console, **terminate the server and delete its disk and any
   snapshots**. Stopping a machine is not deleting it.
6. Check: `docker ps -a` and `docker volume ls` list nothing of this project, and the name no longer
   resolves.

To remove one person's data while the server runs, use the same command as for the first
account with `--delete` (see "Building the server", step 8; `DEPLOYMENT.md` has the details). It removes their account
and everything they own from the live database; **older backups keep it** until they are deleted
(see "Backups").

## What was and was not tried

Tried, on a development machine, with a throwaway copy of this stack (20 invented posts, one demo
account, the invented CV):

- `deploy/backup.sh` (whole database and `--exclude-cv-data`) with **real age 1.1.1** and a freshly
  made key pair: the files are age ciphertext, contain none of the plain text that was searched
  for, and nothing readable or any private key was on the "server" side.
- `deploy/restore.sh` with the real private key: the restored database had the same row counts
  (users, jobs, CVs, applications, matches) and the same hash over every account's email and
  password hash as the source. The copy made with `--exclude-cv-data` had 0 CV rows and an intact
  table with all its columns, and everything else equal. **A wrong key restored nothing** and the
  new database was removed. An existing name was refused.
- The decrypt-and-freshness logic of the pull script, against sample files.
- `deploy/health-check.sh` and the backup and restore scripts under bash with stand-in programs
  (`tests/unit/test_deploy_scripts.py`): ping on success, failure ping and log line on a problem,
  no private key accepted on the server, a failing dump leaves no file.

- **Caddy with the real `deploy/caddy/Caddyfile`**, as a container with its own test certificate
  for `localhost`, in front of a stand-in web server that printed the headers it received. A
  request that carried `X-Forwarded-For: 6.6.6.6, 7.7.7.7`, `X-Client-IP` and `X-Proxy-Secret`
  reached the stand-in with `X-Forwarded-For` set to the one address Caddy saw, with the other two
  headers gone and no `Server` header. A 4 MB body got 413. No HTTP/3 was advertised. Peak
  memory 36 MiB. (The reverse proxy was not in front of the real web server in this check; the
  web server's own handling of those headers was tried separately, and the API only believes
  the address when the shared secret comes with it, which tests cover.)
- The production stack **without** Caddy: it started healthy, sign-in worked, a near-limit PDF
  uploaded and scored, the logs held no secret, and the peaks above were taken.

Not tried: the whole stack **including** Caddy at once; a real server, real DNS or a real
certificate (so the Let's Encrypt part, including renewal, is unverified); the `scp` pull and the scheduled task;
the healthchecks.io (or any) service; cron on a server; the whole-server recovery; mail from
cron; the Arm image; `create_user` against the production database. In the age drill, age itself ran inside a throwaway container because no Age
program is installed on the development machine; the scripts and the key separation (public key
and ciphertext on one side, the private key file on the other) were exactly as described.
