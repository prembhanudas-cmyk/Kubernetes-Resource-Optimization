#!/usr/bin/env bash
# Phase 3: build the image with the HOST Docker daemon, run it, and verify it.
# Evidence: evidence/docker/docker_test.txt
. "$(dirname "$0")/lib.sh"
require docker curl
cd "$PROJECT_ROOT"

LOG=docker/docker_test.txt
NAME=kro-app-test
PORT="${DOCKER_TEST_PORT:-18080}"
mkdir -p "$EVIDENCE_DIR/docker"; : >"$EVIDENCE_DIR/$LOG"

cleanup() { docker rm -f "$NAME" >/dev/null 2>&1 || true; }
trap cleanup EXIT
cleanup

info "building image $IMAGE"
evidence "$LOG" docker build -t "$IMAGE" .
evidence "$LOG" docker image ls "${IMAGE%%:*}"

info "starting container on port $PORT"
evidence "$LOG" docker run -d --name "$NAME" -p "$PORT:8080" -e APP_ENV=docker --read-only --tmpfs /tmp "$IMAGE"

for i in $(seq 1 30); do
  curl -fsS "http://127.0.0.1:$PORT/health" >/dev/null 2>&1 && break
  sleep 1
done

fail=0
check() {  # check <description> <expected-http-code> <path>
  local code; code=$(curl -s -o /tmp/kro_body -w '%{http_code}' "http://127.0.0.1:$PORT$3")
  if [ "$code" = "$2" ]; then ok "$1 -> HTTP $code"; echo "PASS $1 -> HTTP $code $(head -c 200 /tmp/kro_body)" >>"$EVIDENCE_DIR/$LOG"
  else warn "$1 -> HTTP $code (expected $2)"; echo "FAIL $1 -> HTTP $code" >>"$EVIDENCE_DIR/$LOG"; fail=1; fi
}
check "home"            200 "/"
check "health"          200 "/health"
check "ready"           200 "/ready"
check "cpu work"        200 "/work?type=cpu&iterations=50000"
check "memory work"     200 "/work?type=memory&size_mb=20"
check "sleep work"      200 "/work?type=sleep&ms=50"
check "validation"      400 "/work?type=cpu&iterations=-1"
check "metrics"         200 "/metrics"

user=$(docker exec "$NAME" id -u)
[ "$user" = "10001" ] && ok "container runs as non-root uid $user" || { warn "container uid is $user"; fail=1; }
echo "uid=$user" >>"$EVIDENCE_DIR/$LOG"
evidence "$LOG" docker inspect --format 'health={{.State.Health.Status}}' "$NAME" || true
evidence "$LOG" docker logs --tail 15 "$NAME"
evidence "$LOG" docker stats --no-stream "$NAME"

[ "$fail" -eq 0 ] && ok "docker verification passed" || die "docker verification failed (see $EVIDENCE_DIR/$LOG)"
