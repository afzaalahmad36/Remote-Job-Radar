#!/bin/bash
# Runs ONCE, when the database volume is first created (the official postgres image runs every
# file in /docker-entrypoint-initdb.d at that moment and never again). It makes the two
# application roles, installs the pgvector extension (only a superuser may), applies
# grants.sql, and restricts who may connect how:
#   * the superuser `postgres` may connect only through the container's own socket (docker exec),
#     never over the network, so the DB_PASSWORD that sits in .env.prod opens nothing from outside;
#   * the application roles connect to `jobradar` only, with a password (scram-sha-256).
# The two passwords arrive as environment variables of the db service. They are handed to psql as
# variables (roles.sql) and quoted by psql itself, so any character is safe in them.
set -euo pipefail

: "${APP_DB_PASSWORD:?set APP_DB_PASSWORD}"
: "${OWNER_DB_PASSWORD:?set OWNER_DB_PASSWORD}"
[ "${POSTGRES_USER}" = "postgres" ] && [ "${POSTGRES_DB}" = "jobradar" ] || {
  echo "this script is written for POSTGRES_USER=postgres and POSTGRES_DB=jobradar" >&2
  exit 1
}

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v app_pw="$APP_DB_PASSWORD" -v owner_pw="$OWNER_DB_PASSWORD" -f /opt/jobradar-db/roles.sql
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -f /opt/jobradar-db/grants.sql

# The first matching line wins, so ours go in front of the image's own.
hba="$PGDATA/pg_hba.conf"
{
  echo "host all postgres 0.0.0.0/0 reject"
  echo "host all postgres ::/0 reject"
  echo "host jobradar jobradar_owner,jobradar_app 0.0.0.0/0 scram-sha-256"
  echo "host jobradar jobradar_owner,jobradar_app ::/0 scram-sha-256"
  # ...and no other database, not even over the container's own loopback, which the image trusts.
  echo "host all jobradar_owner,jobradar_app 0.0.0.0/0 reject"
  echo "host all jobradar_owner,jobradar_app ::/0 reject"
  cat "$hba"
} >"$hba.new"
chmod 600 "$hba.new"
mv "$hba.new" "$hba"
