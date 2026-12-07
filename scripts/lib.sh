#!/usr/bin/env bash
# Shared helpers for all project scripts. Source it:  . "$(dirname "$0")/lib.sh"
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PROJECT_ROOT

APP_NS="${APP_NS:-kro}"
MON_NS="${MON_NS:-monitoring}"
IMAGE="${IMAGE:-kro-app:1.0.0}"
EVIDENCE_DIR="${EVIDENCE_DIR:-$PROJECT_ROOT/evidence}"
PY="${PY:-python3}"

if [ -t 1 ]; then C_G=$'\e[32m'; C_R=$'\e[31m'; C_Y=$'\e[33m'; C_B=$'\e[34m'; C_0=$'\e[0m'
else C_G=""; C_R=""; C_Y=""; C_B=""; C_0=""; fi

info() { echo "${C_B}[INFO]${C_0} $*"; }
ok()   { echo "${C_G}[ OK ]${C_0} $*"; }
warn() { echo "${C_Y}[WARN]${C_0} $*" >&2; }
die()  { echo "${C_R}[FAIL]${C_0} $*" >&2; exit 1; }

require() {
  local missing=0
  for c in "$@"; do
    command -v "$c" >/dev/null 2>&1 || { warn "required command not found: $c"; missing=1; }
  done
  [ "$missing" -eq 0 ] || die "install the missing tools (see README 'Prerequisites')"
}

# Run a command, show it, and tee its output into an evidence file.
#   evidence <file-relative-to-evidence-dir> <command...>
evidence() {
  local file="$EVIDENCE_DIR/$1"; shift
  mkdir -p "$(dirname "$file")"
  {
    echo "# $(date -Iseconds)"
    echo "\$ $*"
  } >>"$file"
  set +e
  "$@" 2>&1 | tee -a "$file"
  local rc=${PIPESTATUS[0]}
  set -e
  echo "# exit=$rc" >>"$file"
  echo >>"$file"
  return "$rc"
}

minikube_ip() { minikube ip 2>/dev/null; }

app_url()        { echo "http://$(minikube_ip):30080"; }
prometheus_url() { echo "http://$(minikube_ip):30090"; }
grafana_url()    { echo "http://$(minikube_ip):30300"; }

# Wait until the Service has N ready endpoints (pods that passed readiness).
wait_for_endpoints() {
  local want="$1" ns="${2:-$APP_NS}" svc="${3:-kro-app}" timeout="${4:-180}" t=0 n
  while :; do
    n=$(kubectl get endpoints "$svc" -n "$ns" -o jsonpath='{.subsets[*].addresses[*].ip}' 2>/dev/null | wc -w) || n=0
    [ "$n" -eq "$want" ] && return 0
    [ "$t" -ge "$timeout" ] && { warn "endpoints: have $n, want $want after ${timeout}s"; return 1; }
    sleep 2; t=$((t + 2))
  done
}
