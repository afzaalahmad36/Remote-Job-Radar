#!/usr/bin/env bash
# An encrypted backup of the database. Run it on the server, from the folder that holds
# docker-compose.prod.yml, by cron (docs/PRODUCTION_SERVER.md, "Backups").
#
#   deploy/backup.sh                     the whole database
#   deploy/backup.sh --exclude-cv-data   everything except the rows of `cvs` (the CV text) and
#                                        `application_profiles` (name, phone, links for job forms)
#
# The dump is encrypted AS IT IS WRITTEN with age (https://age-encryption.org) to the PUBLIC keys in
# BACKUP_RECIPIENTS, so no unencrypted copy is ever on the server's disk. The matching PRIVATE key
# lives on your own machine, never here, so someone who gets into the server cannot read old
# backups. The script refuses to run if a private key is found in the recipients file.
#
# Settings (environment):
#   BACKUP_RECIPIENTS  file with age public keys, one per line (default /etc/jobradar/backup-recipients.txt)
#   BACKUP_DIR         where the encrypted files go (default /var/backups/jobradar)
#   BACKUP_KEEP_DAYS   delete encrypted files older than this (default 7). A deleted CV or
#                      application stays in every backup until that one is deleted.
#   BACKUP_PING_URL    optional: a monitoring URL called on success, and with /fail appended on
#                      failure (a dead-man's-switch service such as healthchecks.io: it alerts you
#                      when no success arrives)
#   COMPOSE_CMD        how to call Compose (default: docker compose -f docker-compose.prod.yml --env-file .env.prod)
#   AGE                the age program (default: age)
set -euo pipefail
umask 077

RECIPIENTS="${BACKUP_RECIPIENTS:-/etc/jobradar/backup-recipients.txt}"
DIR="${BACKUP_DIR:-/var/backups/jobradar}"
KEEP_DAYS="${BACKUP_KEEP_DAYS:-7}"
AGE_BIN="${AGE:-age}"
read -r -a COMPOSE <<<"${COMPOSE_CMD:-docker compose -f docker-compose.prod.yml --env-file .env.prod}"

dump_args=(-U postgres -Fc)
suffix=""
case "${1:-}" in
  "") ;;
  --exclude-cv-data)
    # The tables stay (empty), so a restore has the same schema.
    dump_args+=(--exclude-table-data=cvs --exclude-table-data=application_profiles)
    suffix="-without-cv-data"
    ;;
  *)
    echo "usage: $0 [--exclude-cv-data]" >&2
    exit 2
    ;;
esac

ping() { # $1: "" for success, "/fail" for failure. A monitoring problem never fails the backup.
  [ -n "${BACKUP_PING_URL:-}" ] && curl -fsS -m 10 --retry 3 -o /dev/null "${BACKUP_PING_URL}$1" || true
}
partial=""
failed() {
  [ -n "$partial" ] && rm -f "$partial"
  logger -t jobradar-backup -p user.err "backup FAILED" 2>/dev/null || true
  ping /fail
  echo "backup FAILED" >&2
}
trap failed ERR

[ -r "$RECIPIENTS" ] || { echo "cannot read $RECIPIENTS" >&2; false; }
if grep -q "AGE-SECRET-KEY" "$RECIPIENTS"; then
  echo "refusing to run: $RECIPIENTS holds a PRIVATE key. Keep it off the server; list public keys (age1...) only." >&2
  false
fi
grep -q '^age1' "$RECIPIENTS" || { echo "$RECIPIENTS has no age public key (a line starting age1)" >&2; false; }

mkdir -p "$DIR"
chmod 700 "$DIR"
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
final="$DIR/jobradar-${stamp}${suffix}.dump.age"
partial="$DIR/.partial-$$"

# pg_dump writes to the pipe, age encrypts it into the partial file: nothing readable is stored.
"${COMPOSE[@]}" exec -T db pg_dump "${dump_args[@]}" jobradar | "$AGE_BIN" -R "$RECIPIENTS" >"$partial"
[ -s "$partial" ] || { echo "the backup is empty" >&2; false; }
mv "$partial" "$final"
partial=""
chmod 600 "$final"

# Old ones go, so personal data is not kept longer than you decided.
find "$DIR" -maxdepth 1 -name 'jobradar-*.dump.age' -mtime "+${KEEP_DAYS}" -delete

logger -t jobradar-backup "backup written: $(basename "$final") ($(wc -c <"$final") bytes)" 2>/dev/null || true
echo "$final"
ping ""
