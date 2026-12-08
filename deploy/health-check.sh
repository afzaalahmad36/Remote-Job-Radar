#!/usr/bin/env bash
# Is the whole path up? Run it by cron every few minutes, on the server, from the folder that holds
# docker-compose.prod.yml (docs/PRODUCTION_SERVER.md, "Watching it").
#
# It asks two questions:
#  1. the API's readiness (database and Redis answer), from inside the API container, because the
#     API is not reachable from outside on purpose;
#  2. the public sign-in page through the real name, certificate and Caddy.
# If both are fine it calls HEALTH_PING_URL; otherwise it calls HEALTH_PING_URL/fail and writes an
# error to the system log. With a dead-man's-switch service (healthchecks.io has a free plan) a
# missing call is an alert too, which also covers the whole server being down. The calls carry no
# data. Without HEALTH_PING_URL it only logs and sets its exit status.
#   SITE_ADDRESS     the public name (read from .env.prod if not set)
#   COMPOSE_CMD      how to call Compose (default: docker compose -f docker-compose.prod.yml --env-file .env.prod)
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

ping() { [ -n "${HEALTH_PING_URL:-}" ] && curl -fsS -m 10 --retry 3 -o /dev/null "${HEALTH_PING_URL}$1" >/dev/null 2>&1; true; }

if [ ${#problems[@]} -eq 0 ]; then
  ping ""
  exit 0
fi
logger -t jobradar-health -p user.err "UNHEALTHY: ${problems[*]}" 2>/dev/null || true
echo "UNHEALTHY: ${problems[*]}" >&2
ping /fail
exit 1
