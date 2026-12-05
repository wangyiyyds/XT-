#!/usr/bin/env bash
set -u

B=/opt/zhiying-ai/backups/TKT-AI-105-20260804-014702
APP=/opt/zhiying-ai/app
NEW="$B/next-app"
ORIG="$B/app.original"
FAILED="$B/app.failed"
COMPOSE=(-p zhiying_ai -f docker-compose.yml -f docker-compose.production.yml)

rollback_ai105() {
  set +e
  printf '__AI105_ROLLBACK_START__\n'
  if [ -d "$APP" ]; then
    cd "$APP"
    docker compose "${COMPOSE[@]}" down >/dev/null 2>&1
    if [ ! -e "$FAILED" ]; then mv "$APP" "$FAILED"; fi
  fi
  if [ -d "$ORIG" ] && [ ! -e "$APP" ]; then mv "$ORIG" "$APP"; fi
  cd "$APP"
  docker compose "${COMPOSE[@]}" up -d
  for i in $(seq 1 60); do
    RUNNING=$(docker compose "${COMPOSE[@]}" ps --services --status running | wc -l)
    if [ "$RUNNING" -eq 5 ] && curl -fsS --max-time 3 http://127.0.0.1:18000/api/v1/health >/dev/null 2>&1; then
      printf '__AI105_ROLLBACK_HEALTHY__\n'
      exit 42
    fi
    sleep 2
  done
  printf '__AI105_ROLLBACK_FAILED__\n'
  exit 43
}

set -e
test -d "$APP"
test -d "$NEW"
test ! -e "$ORIG"
test ! -e "$FAILED"
test "$(sha256sum "$B/app-code-before.tar.gz" | cut -d' ' -f1)" = f19a117545f3cfc8be4b906b97ec9ad72836807afcc2e0fa43c3317b623b91fa
test "$(sha256sum "$B/content_platform.before.dump" | cut -d' ' -f1)" = 7f3c56bedd0afba97a80c99194c6c92f61c4172b426e4504e4c42011207b95dd
curl -fsS --max-time 5 http://127.0.0.1:18000/api/v1/health >/dev/null
printf '__AI105_SWITCH_START__\n'

cd "$APP"
docker compose "${COMPOSE[@]}" down || exit 31
mv "$APP" "$ORIG" || { cd "$APP" && docker compose "${COMPOSE[@]}" up -d; exit 32; }
mv "$NEW" "$APP" || { mv "$ORIG" "$APP"; cd "$APP"; docker compose "${COMPOSE[@]}" up -d; exit 33; }
cd "$APP"
docker compose "${COMPOSE[@]}" up -d || rollback_ai105

READY=0
for i in $(seq 1 60); do
  RUNNING=$(docker compose "${COMPOSE[@]}" ps --services --status running | wc -l)
  if [ "$RUNNING" -eq 5 ] && curl -fsS --max-time 3 http://127.0.0.1:18000/api/v1/health >/dev/null 2>&1; then
    READY=1
    break
  fi
  sleep 2
done
if [ "$READY" -ne 1 ]; then rollback_ai105; fi

BID=$(docker ps -q --filter label=com.docker.compose.project=zhiying_ai --filter label=com.docker.compose.service=backend)
test -n "$BID"
docker exec "$BID" python -m alembic current 2>&1 | tee "$B/alembic.after.txt"
RUNNING=$(docker compose "${COMPOSE[@]}" ps --services --status running | wc -l)
printf '__AI105_SWITCH_HEALTHY__\nRUNNING=%s\n' "$RUNNING"
docker compose "${COMPOSE[@]}" ps
printf '__AI105_SWITCH_END__\n'
