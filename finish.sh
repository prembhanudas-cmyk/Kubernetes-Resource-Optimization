#!/usr/bin/env bash
# Runs every remaining project step in order and saves the whole output to
# evidence/finish_run.log, so it can be checked afterwards.
#   ./finish.sh
cd "$(dirname "$0")"
[ -f .venv/bin/activate ] && . .venv/bin/activate
mkdir -p evidence
LOG=evidence/finish_run.log
exec > >(tee "$LOG") 2>&1
docker context use default >/dev/null 2>&1   # silences the "context not found" warning

declare -A STATUS
step() {  # step <name> <command...>
  local name="$1"; shift
  echo; echo "=================================================================="
  echo ">>> $name   ($(date '+%H:%M:%S'))"
  echo "=================================================================="
  if "$@"; then STATUS[$name]=OK; else STATUS[$name]=FAILED; fi
  echo ">>> $name: ${STATUS[$name]}"
}

echo ">>> Waiting for monitoring images to finish downloading (up to 30 min on slow internet)"
for d in prometheus kube-state-metrics grafana; do
  kubectl -n monitoring rollout status deployment/$d --timeout=1800s
done

step "1 Monitoring (Prometheus + Grafana)" ./scripts/deploy_monitoring.sh
if [ "${STATUS[1 Monitoring (Prometheus + Grafana)]}" != OK ]; then
  echo "Monitoring failed - stopping here. Paste evidence/finish_run.log to Claude."; exit 1
fi
./scripts/access_info.sh

step "2 QoS demonstration" ./scripts/qos_demo.sh

echo
echo "******************************************************************"
echo "*  LOAD TEST STARTING (about 20 minutes).                        *"
echo "*  Open Grafana now (URL + password printed above) and take 2-3  *"
echo "*  screenshots. Save them in ~/DEVOPS_PBL/evidence/screenshots/  *"
echo "******************************************************************"
step "3 Load tests (1/2/3/5 replicas + CPU profiles)" ./load-testing/run_experiments.sh
step "4 Optimisation engine" python3 -m optimizer.engine
step "5 System tests (20 cases)" ./scripts/system_test.sh
step "6 Word + PDF documentation" python3 docs/build_docs.py

echo; echo "======================= SUMMARY ======================="
for k in "1 Monitoring (Prometheus + Grafana)" "2 QoS demonstration" "3 Load tests (1/2/3/5 replicas + CPU profiles)" \
         "4 Optimisation engine" "5 System tests (20 cases)" "6 Word + PDF documentation"; do
  printf "%-50s %s\n" "$k" "${STATUS[$k]:-not run}"
done
echo "Full log: $LOG"
echo "Tell Claude 'done' - it can read this log and check everything."
