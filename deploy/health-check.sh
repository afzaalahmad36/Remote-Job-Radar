#!/usr/bin/env bash
# Is the whole path up? Run it by cron every few minutes, on the server, from the folder that holds
# docker-compose.prod.yml (docs/PRODUCTION_SERVER.md, "Watching it").
#
# It asks these questions:
#  1. the API's readiness (database and Redis answer), from inside the API container, because the
#     API is not reachable from outside on purpose;
#  2. the public sign-in page through the real name, certificate and Caddy;
#  3. is background work running? The beat heartbeat (a Redis key a worker refreshes every minute,
#     see app/tasks/heartbeat.py) exists, so beat is scheduling and a worker is taking tasks;
#  4. do the api, worker, worker-embed and web containers report healthy (Compose does not restart
#     an unhealthy one, so nobody else would notice);
#  5. did ingestion run? If any source is active, at least one was synced (or created) within two
#     ingest intervals. One broken feed does not trip this; all feeds failing, or no ingest at all,
#     does.
# If both are fine it calls HEALTH_PING_URL; otherwise it calls HEALTH_PING_URL/fail and writes an
# error to the system log. With a dead-man's-switch service (healthchecks.io has a free plan) a
# missing call is an alert too, which also covers the whole server being down. The calls carry no
# data. Without HEALTH_PING_URL it only logs and sets its exit status.
#   SITE_ADDRESS     the public name (read from .env.prod if not set)
#   COMPOSE_CMD      how to call Compose (default: docker compose -f docker-compose.prod.yml --env-file .env.prod)
#   INGEST_INTERVAL_MINUTES  how often sources are synced (read from .env.prod if not set; default 30)
set -uo pipefail

read -r -a COMPOSE <<<"${COMPOSE_CMD:-docker compose -f docker-compose.prod.yml --env-file .env.prod}"
site="${SITE_ADDRESS:-}"
if [ -z "$site" ] && [ -r .env.prod ]; then
  site="$(grep '^SITE_ADDRESS=' .env.prod | head -1 | cut -d= -f2-)"
fi

problems=()
"${COMPOSE[@]}" exec -T api python -c \
  "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/api/v1/health/ready', timeout=8).status == 200 else 1)" \
  >/dev/null 2>&1 || problems+=("the API is not ready (database or Redis)")
if [ -n "$site" ]; then
  curl -fsS -m 15 -o /dev/null "https://${site}/login" >/dev/null 2>&1 || problems+=("https://${site}/login does not answer")
else
  problems+=("SITE_ADDRESS is not set")
fi

# 3. The pulse. `redis-cli exists` prints 1 or 0. The password comes from the container's own
# environment (REDIS_PASSWORD), not from this script's command line.
beat="$("${COMPOSE[@]}" exec -T redis sh -c 'REDISCLI_AUTH="$REDIS_PASSWORD" redis-cli exists heartbeat:beat' 2>/dev/null | tr -d '[:space:]')"
[ "$beat" = "1" ] || problems+=("no beat heartbeat: beat or the worker is not running")

# 4. Container health. A service that has no container, or whose health is not "healthy", is named.
for service in api worker worker-embed web; do
  cid="$("${COMPOSE[@]}" ps -q "$service" 2>/dev/null | head -1)"
  state=""
  [ -n "$cid" ] && state="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$cid" 2>/dev/null)"
  [ "$state" = "healthy" ] || problems+=("$service is not healthy (${state:-not running})")
done

# 5. Ingestion. "active|recent": how many sources are active, and how many of those were synced or
# created within two intervals. Active sources and none recent means ingest has stopped.
interval="${INGEST_INTERVAL_MINUTES:-}"
if [ -z "$interval" ] && [ -r .env.prod ]; then
  interval="$(grep '^INGEST_INTERVAL_MINUTES=' .env.prod | head -1 | cut -d= -f2-)"
fi
case "$interval" in ''|*[!0-9]*) interval=30 ;; esac  # unset or not a number: the default
window=$((interval * 2))
counts="$("${COMPOSE[@]}" exec -T db psql -U postgres -d jobradar -tA -F '|' -c "select count(*) filter (where is_active), count(*) filter (where is_active and (last_synced_at > now() - interval '${window} minutes' or created_at > now() - interval '${window} minutes')) from sources" 2>/dev/null | tr -d '[:space:]')"
case "$counts" in
  *'|'*)
    active="${counts%%|*}"
    recent="${counts##*|}"
    if [ "$active" != "0" ] && [ "$recent" = "0" ]; then
      problems+=("ingest has stopped: no source was synced in the last ${window} minutes")
    fi
    ;;
  *) problems+=("could not read the sources table") ;;
esac

ping() { [ -n "${HEALTH_PING_URL:-}" ] && curl -fsS -m 10 --retry 3 -o /dev/null "${HEALTH_PING_URL}$1" >/dev/null 2>&1; true; }

if [ ${#problems[@]} -eq 0 ]; then
  ping ""
  exit 0
fi
logger -t jobradar-health -p user.err "UNHEALTHY: ${problems[*]}" 2>/dev/null || true
echo "UNHEALTHY: ${problems[*]}" >&2
ping /fail
exit 1
