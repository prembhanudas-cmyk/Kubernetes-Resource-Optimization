#!/usr/bin/env bash
# Phase 1/4 helper: verify every prerequisite tool and print its version.
# Output is also saved to evidence/environment.txt
. "$(dirname "$0")/lib.sh"

OUT="$EVIDENCE_DIR/environment.txt"
mkdir -p "$EVIDENCE_DIR"
: >"$OUT"
fail=0

check() {  # check <name> <version command...>
  local name="$1"; shift
  if command -v "$name" >/dev/null 2>&1; then
    local v; v=$( { "$@" 2>&1 || true; } | head -n 2 | tr "\n" " " ) || true
    ok "$name: $v"; echo "OK   $name: $v" >>"$OUT"
  else
    warn "$name: NOT INSTALLED"; echo "MISS $name" >>"$OUT"; fail=1
  fi
}

info "Host: $(uname -srm)"; echo "host: $(uname -srm)" >>"$OUT"
check python3  python3 --version
check docker   docker --version
check minikube minikube version --short
check kubectl  kubectl version --client
check ansible-playbook ansible-playbook --version
check ab       ab -V
check git      git --version
check curl     curl --version

if command -v python3 >/dev/null; then
  if python3 -c "import pandas, matplotlib, docx, yaml" 2>/dev/null; then
    ok "python tool packages (pandas, matplotlib, python-docx, PyYAML) importable"
    echo "OK   python packages" >>"$OUT"
  else
    warn "python packages missing: pip install -r requirements-tools.txt"
    echo "MISS python packages" >>"$OUT"; fail=1
  fi
fi

if command -v docker >/dev/null && ! docker info >/dev/null 2>&1; then
  warn "docker is installed but the daemon is not reachable (is it running? is your user in the 'docker' group?)"
  echo "FAIL docker daemon" >>"$OUT"; fail=1
fi

echo "cpus: $(nproc 2>/dev/null || echo ?)  memory: $(free -h 2>/dev/null | awk '/Mem:/{print $2}')" | tee -a "$OUT"
[ "$fail" -eq 0 ] && ok "environment ready" || die "environment incomplete (see above)"
