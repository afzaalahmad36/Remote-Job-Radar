#!/usr/bin/env bash
# Restore an encrypted backup into a NEW database, then print row counts, so you can look before
# anything live is touched. Run it where your PRIVATE age key is (your own machine for a restore
# test; for a real recovery see docs/PRODUCTION_SERVER.md, "Restoring").
#
#   deploy/restore.sh --identity KEY.txt [--into NAME] FILE.dump.age
#
# It decrypts on this machine and streams the dump into the `db` container of the Compose project
# in the current folder, then hands the restored objects to the database's owner role and applies
# deploy/postgres/grants.sql (grants belong to one database, so a new one needs them again). It refuses a database that already exists. It never touches `jobradar`
# unless you name it, and then still only if it does not exist.
#   COMPOSE_CMD   how to call Compose (default: docker compose -f docker-compose.prod.yml --env-file .env.prod)
#   AGE           the age program (default: age)
set -euo pipefail

AGE_BIN="${AGE:-age}"
read -r -a COMPOSE <<<"${COMPOSE_CMD:-docker compose -f docker-compose.prod.yml --env-file .env.prod}"
identity=""
target="jobradar_restored"
file=""
while [ $# -gt 0 ]; do
  case "$1" in
    --identity) identity="${2:?--identity needs a file}"; shift 2 ;;
    --into) target="${2:?--into needs a database name}"; shift 2 ;;
    -*) echo "unknown option $1" >&2; exit 2 ;;
    *) file="$1"; shift ;;
  esac
done
[ -n "$identity" ] && [ -n "$file" ] || { echo "usage: $0 --identity KEY.txt [--into NAME] FILE.dump.age" >&2; exit 2; }
[[ "$target" =~ ^[a-z_][a-z0-9_]*$ ]] || { echo "the database name may use a-z, 0-9 and _ only" >&2; exit 2; }
[ -r "$file" ] && [ -r "$identity" ] || { echo "cannot read the dump or the key" >&2; exit 2; }

psql=("${COMPOSE[@]}" exec -T db psql -U postgres -v ON_ERROR_STOP=1 -tA)
exists="$("${psql[@]}" -c "select 1 from pg_database where datname = '$target'")"
[ -z "$exists" ] || { echo "database $target already exists: choose another name with --into" >&2; exit 1; }

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[ -r "$here/postgres/grants.sql" ] || { echo "cannot read $here/postgres/grants.sql" >&2; exit 2; }

created=""
cleanup() { # a failed restore must not leave a half-filled database behind
  if [ -n "$created" ]; then
    "${psql[@]}" -c "drop database if exists $target" >/dev/null 2>&1 || true
    echo "the restore failed; the new database $target was removed" >&2
  fi
}
trap cleanup EXIT
"${psql[@]}" -c "create database $target"
created=1
# The key never goes to the server: it decrypts here, and only the plain dump travels (to the
# database container's own stdin).
"$AGE_BIN" -d -i "$identity" "$file" | "${COMPOSE[@]}" exec -T db pg_restore -U postgres -d "$target" --exit-on-error --no-owner
# Roles are shared by the whole server, so they exist already; the grants are per database.
"${COMPOSE[@]}" exec -T db psql -U postgres -d "$target" -v ON_ERROR_STOP=1 -q -f - <"$here/postgres/grants.sql"
created="" # it worked: keep it

echo "restored into $target; rows per table:"
"${psql[@]}" -d "$target" -c "select 'users', count(*) from users union all select 'jobs', count(*) from jobs union all select 'cvs', count(*) from cvs union all select 'applications', count(*) from applications union all select 'job_matches', count(*) from job_matches"
