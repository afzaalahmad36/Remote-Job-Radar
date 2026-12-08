# Production server runbook

> **Status: not deployed.** Everything here was written and tried on a development machine with
> Caddy's own test certificate. **A real certificate was never issued**, no server was created, and
> the Arm image was not built. Treat the steps as a checked draft, not a record of a live system.
> What was and was not tried is listed in [the last section](#what-was-and-was-not-tried).

This is the runbook for one Linux server that runs `docker-compose.prod.yml` behind Caddy. The
settings live in `.env.prod` (from `.env.prod.example`); the scripts are in `deploy/`.
`docs/DEPLOYMENT.md` is the shorter checklist of what the application itself needs.

Commands assume you are in the folder that holds `docker-compose.prod.yml`, and a shell alias:

```bash
alias prod='docker compose -f docker-compose.prod.yml --env-file .env.prod'
```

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
table** (the table itself is kept, empty). A backup then never holds a CV's text, the skills list
or the CV's embedding. **Recommended for every instance other people can sign up to or be given an
account on.** What it costs: after a restore, every user has to upload their CV again, and their
stored match scores stay until the next scoring run removes them. What it does **not** remove:
account emails and password hashes, preference notes, application notes and drafts, and the jobs.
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

### Recovering a server after a loss

1. On a new server, install Docker, copy the repository and your `.env.prod` there, start the stack
   once, then `prod stop api worker worker-embed beat web`.
2. From your computer, decrypt locally and stream into the new server, so the private key and the
   plain dump never rest on it (`ssh` encrypts the stream):

   ```bash
   age -d -i jobradar-backup-key.txt jobradar-20261207T023000Z.dump.age |
     ssh deploy@new-server "cd /srv/jobradar && docker compose -f docker-compose.prod.yml --env-file .env.prod exec -T db sh -c 'psql -U postgres -c \"drop database jobradar\" -c \"create database jobradar\" && pg_restore -U postgres -d jobradar --exit-on-error --no-owner'"
   ```

3. `prod up -d`. The API runs the migrations on start; if the dump is older than the code, that
   brings the schema forward.
4. Sign in and look. With a dump made with `--exclude-cv-data`, every user's CV is gone and has to
   be uploaded again.

**Tried:** the `restore.sh` path, with a real age key, against a throwaway database (see "What
was and was not tried"). **Not tried:** the whole-server recovery above.

## Watching it

Alerts are **log lines plus the readiness endpoint** (decision recorded in `DEPLOYMENT.md`); there
is no outside service built in. Two small scripts make those two reach you:

`deploy/health-check.sh`, run every 5 minutes by cron on the server, asks (1) the API's readiness
from inside its container (the API is not public, so it cannot be asked from outside) and (2) the
public sign-in page through the real name, certificate and Caddy. If both pass it calls
`HEALTH_PING_URL`; if not, it calls `HEALTH_PING_URL/fail` and writes an error to the system log.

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

To remove one person's data while the server runs: `python -m scripts.create_user EMAIL --delete`
(inside the API container, with `--allow-production`; see `DEPLOYMENT.md`). It removes their account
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

Not tried: a real server, real DNS or a real certificate; the `scp` pull and the scheduled task;
the healthchecks.io (or any) service; cron on a server; the whole-server recovery; mail from
cron; the Arm image. In the age drill, age itself ran inside a throwaway container because no Age
program is installed on the development machine; the scripts and the key separation (public key
and ciphertext on one side, the private key file on the other) were exactly as described.
