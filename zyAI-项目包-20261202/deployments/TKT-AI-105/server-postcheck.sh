#!/usr/bin/env bash
set -u

B=/opt/zhiying-ai/backups/TKT-AI-105-20260804-014702
APP=/opt/zhiying-ai/app
PASS=1

mark() {
  if [ "$2" = "1" ]; then
    printf '%s=PASS\n' "$1"
  else
    printf '%s=FAIL\n' "$1"
    PASS=0
  fi
}

cd "$APP" || exit 0
HOST=$(hostname)
TOTAL=$(docker ps -q | wc -l)
TARGET=$(docker ps -q --filter label=com.docker.compose.project=zhiying_ai | wc -l)
H=$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' zhiying_ai-backend-1 2>/dev/null || echo missing)
RESTARTS=$(docker inspect -f '{{.RestartCount}}' $(docker ps -q --filter label=com.docker.compose.project=zhiying_ai) 2>/dev/null | awk '{s+=$1} END{print s+0}')
ss -lntH | awk '{print $1"|"$4}' | sort -u > "$B/listeners.normalized.final.txt"
LISTENER_COUNT=$(wc -l < "$B/listeners.normalized.final.txt")
LISTENER_SHA=$(sha256sum "$B/listeners.normalized.final.txt" | cut -d' ' -f1)
ENV_MODE=$(stat -c '%a' .env 2>/dev/null || echo missing)
ENV_SHA=$(sha256sum .env 2>/dev/null | cut -d' ' -f1)
sha256sum -c "$B/source-files.lf.sha256" >/dev/null 2>&1
SOURCE_OK=$?
HOME_CODE=$(curl -sS -o /dev/null -w '%{http_code}' --max-time 8 http://127.0.0.1:18000/ 2>/dev/null || echo 000)
HEALTH_CODE=$(curl -sS -o "$B/health.final.json" -w '%{http_code}' --max-time 8 http://127.0.0.1:18000/api/v1/health 2>/dev/null || echo 000)
DOCS_CODE=$(curl -sS -o /dev/null -w '%{http_code}' --max-time 8 http://127.0.0.1:18000/docs 2>/dev/null || echo 000)
AUTH_CODE=$(curl -sS -o /dev/null -w '%{http_code}' --max-time 8 http://127.0.0.1:18000/api/v1/workspaces 2>/dev/null || echo 000)
ERRORS=$(docker compose -p zhiying_ai -f docker-compose.yml -f docker-compose.production.yml logs --since 20m backend worker beat 2>&1 | grep -Eci 'traceback|fatal|uncaught|sqlstate' || true)
REV=$(docker exec zhiying_ai-backend-1 python -m alembic current 2>/dev/null | tail -n1)

printf '__AI105_POSTCHECK_DIAGNOSTIC__\n'
printf 'HOST=%s\nCONTAINERS=%s/%s\nHEALTH=%s\nRESTARTS=%s\nLISTENERS=%s/%s\nLOOP=%s,%s,%s\nAUTH=%s\nERRORS=%s\nREV=%s\n' "$HOST" "$TARGET" "$TOTAL" "$H" "$RESTARTS" "$LISTENER_COUNT" "$LISTENER_SHA" "$HOME_CODE" "$HEALTH_CODE" "$DOCS_CODE" "$AUTH_CODE" "$ERRORS" "$REV"
mark HOST "$([ "$HOST" = iZ2ze7j78cztapjxez341xZ ] && echo 1 || echo 0)"
mark CONTAINERS "$([ "$TOTAL" -eq 5 ] && [ "$TARGET" -eq 5 ] && echo 1 || echo 0)"
mark HEALTH "$([ "$H" = healthy ] && [ "$RESTARTS" -eq 0 ] && echo 1 || echo 0)"
mark LISTENERS "$([ "$LISTENER_COUNT" -eq 46 ] && [ "$LISTENER_SHA" = a36342fd09e6f9d2ea7165905276b0315fb35eb4fd79c394df0932d1271fa2d7 ] && echo 1 || echo 0)"
mark ENV "$([ "$ENV_MODE" = 600 ] && [ "$ENV_SHA" = f0e2420651091680c3f472e5f1cec7f36108899620f471cfa6cd67a54aeac677 ] && echo 1 || echo 0)"
mark SOURCE "$([ "$SOURCE_OK" -eq 0 ] && echo 1 || echo 0)"
mark LOOPBACK "$([ "$HOME_CODE" = 200 ] && [ "$HEALTH_CODE" = 200 ] && [ "$DOCS_CODE" = 200 ] && echo 1 || echo 0)"
mark AUTH "$([ "$AUTH_CODE" = 401 ] || [ "$AUTH_CODE" = 403 ] || [ "$AUTH_CODE" = 404 ]; [ $? -eq 0 ] && echo 1 || echo 0)"
mark LOGS "$([ "$ERRORS" -eq 0 ] && echo 1 || echo 0)"
printf 'OVERALL=%s\n' "$([ "$PASS" -eq 1 ] && echo PASS || echo FAIL)"
printf '__AI105_POSTCHECK_DIAGNOSTIC_END__\n'
exit 0
