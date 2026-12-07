#!/usr/bin/env bash
# Phase 7: performance experiments with Apache Benchmark.
#
# Experiment A (replica_scaling): same resources, replicas = 1, 2, 3, 5
# Experiment B (resource_profile): fixed replicas, different CPU limits
#
# Every test uses the SAME parameters (documented in results/test_parameters.txt):
#   endpoint, concurrency, fixed duration, warm-up, settle time.
# Results:
#   results/experiments.csv        one row per configuration (ab + resource usage)
#   results/resource_samples.csv   raw kubectl-top samples taken during the tests
#   results/raw/<run>/*.txt        untouched ab output for every test
#
# Override any parameter, e.g.:  DURATION=90 CONCURRENCY=30 ./load-testing/run_experiments.sh
. "$(dirname "$0")/../scripts/lib.sh"
require kubectl minikube curl python3
cd "$PROJECT_ROOT"

AB_MODE="${AB_MODE:-host}"                 # host = ab on laptop -> NodePort; cluster = ab in a pod -> ClusterIP
WORK_PATH="${WORK_PATH:-/work?type=cpu&iterations=20000}"
CONCURRENCY="${CONCURRENCY:-20}"
DURATION="${DURATION:-60}"                 # seconds per test (fixed-time tests give comparable resource samples)
WARMUP_REQUESTS="${WARMUP_REQUESTS:-200}"
SETTLE="${SETTLE:-20}"                     # seconds to wait after scaling before measuring
SAMPLE_INTERVAL="${SAMPLE_INTERVAL:-5}"
REPLICAS_LIST="${REPLICAS_LIST:-1 2 3 5}"
BASE_CPU_REQ="${BASE_CPU_REQ:-100m}"; BASE_CPU_LIM="${BASE_CPU_LIM:-500m}"
BASE_MEM_REQ="${BASE_MEM_REQ:-64Mi}"; BASE_MEM_LIM="${BASE_MEM_LIM:-256Mi}"
PROFILE_REPLICAS="${PROFILE_REPLICAS:-2}"
# cpu_request:cpu_limit:mem_request:mem_limit
PROFILES="${PROFILES:-100m:250m:64Mi:256Mi 250m:500m:64Mi:256Mi 500m:1000m:128Mi:256Mi}"
SKIP_PROFILES="${SKIP_PROFILES:-0}"

RUN_ID="${RUN_ID:-$(date +%Y%m%d-%H%M%S)}"
RES="$PROJECT_ROOT/results"
RAW="$RES/raw/$RUN_ID"
CSV="$RES/experiments.csv"
SAMPLES="$RES/resource_samples.csv"
mkdir -p "$RAW"
[ -s "$SAMPLES" ] || echo "run_id,config_id,epoch,pod,cpu_m,mem_mi" >"$SAMPLES"

if [ "$AB_MODE" = host ]; then
  require ab
  TARGET="$(app_url)$WORK_PATH"
else
  TARGET="http://kro-app.$APP_NS.svc.cluster.local$WORK_PATH"
fi
PROM="$(prometheus_url)"
NODE_CPU=$(kubectl get nodes -o jsonpath='{.items[0].status.allocatable.cpu}')
NODE_MEM=$(kubectl get nodes -o jsonpath='{.items[0].status.allocatable.memory}')

cat >"$RAW/test_parameters.txt" <<EOF
run_id=$RUN_ID
date=$(date -Iseconds)
ab_mode=$AB_MODE
target=$TARGET
concurrency=$CONCURRENCY
duration_seconds=$DURATION
warmup_requests=$WARMUP_REQUESTS
settle_seconds=$SETTLE
sample_interval_seconds=$SAMPLE_INTERVAL
replicas_list=$REPLICAS_LIST
base_resources=cpu $BASE_CPU_REQ/$BASE_CPU_LIM memory $BASE_MEM_REQ/$BASE_MEM_LIM
profiles=$PROFILES (replicas=$PROFILE_REPLICAS)
node_allocatable=cpu $NODE_CPU memory $NODE_MEM
host=$(uname -srm) cpus=$(nproc 2>/dev/null || echo ?)
kubectl=$(kubectl version --client 2>/dev/null | head -1)
EOF
cp "$RAW/test_parameters.txt" "$RES/test_parameters.txt"
info "parameters:"; cat "$RAW/test_parameters.txt"

run_ab() {  # run_ab <requests-or-0> <duration-or-0> <outfile>
  local n="$1" t="$2" out="$3" args
  if [ "$t" -gt 0 ]; then args="-t $t -n 10000000"; else args="-n $n"; fi
  if [ "$AB_MODE" = host ]; then
    # -s socket timeout, -r keep going on socket errors (they are counted as failures)
    ab $args -l -c "$CONCURRENCY" -s 30 -r "$TARGET" >"$out" 2>&1 || true
  else
    kubectl -n "$APP_NS" delete pod ab-client --ignore-not-found --wait=true >/dev/null
    kubectl -n "$APP_NS" run ab-client --restart=Never --image=httpd:2.4-alpine --command -- \
      ab $args -l -c "$CONCURRENCY" -s 30 -r "$TARGET" >/dev/null
    kubectl -n "$APP_NS" wait --for=jsonpath='{.status.phase}'=Succeeded pod/ab-client --timeout=$((t + 180))s >/dev/null || true
    kubectl -n "$APP_NS" logs ab-client >"$out" 2>&1 || true
    kubectl -n "$APP_NS" delete pod ab-client --ignore-not-found >/dev/null
  fi
}

sampler() {  # background: kubectl top every SAMPLE_INTERVAL seconds
  local config_id="$1"
  while :; do
    kubectl -n "$APP_NS" top pods -l app=kro-app --no-headers 2>/dev/null | \
      awk -v r="$RUN_ID" -v c="$config_id" -v e="$(date +%s)" \
        '{cpu=$2; mem=$3; sub(/m$/,"",cpu); if (mem ~ /Mi$/) {sub(/Mi$/,"",mem)} else if (mem ~ /Gi$/) {sub(/Gi$/,"",mem); mem=mem*1024}
          print r","c","e","$1","cpu","mem}' >>"$SAMPLES" || true
    sleep "$SAMPLE_INTERVAL"
  done
}

restarts() {
  kubectl -n "$APP_NS" get pods -l app=kro-app -o jsonpath='{range .items[*]}{.status.containerStatuses[0].restartCount}{"\n"}{end}' \
    | awk '{s+=$1} END {print s+0}'
}

run_config() {  # run_config <experiment> <replicas> <cpu_req> <cpu_lim> <mem_req> <mem_lim>
  local exp="$1" reps="$2" creq="$3" clim="$4" mreq="$5" mlim="$6"
  local cid="${exp}_r${reps}_c${creq}-${clim}_m${mreq}-${mlim}"
  info "=== $cid ==="
  kubectl -n "$APP_NS" set resources deployment/kro-app -c app \
    --requests="cpu=$creq,memory=$mreq" --limits="cpu=$clim,memory=$mlim" >/dev/null
  kubectl -n "$APP_NS" scale deployment/kro-app --replicas="$reps" >/dev/null
  kubectl -n "$APP_NS" rollout status deployment/kro-app --timeout=300s
  # wait until old pods from the rollout are gone and exactly $reps are ready
  local t=0
  while [ "$(kubectl -n "$APP_NS" get pods -l app=kro-app --no-headers 2>/dev/null | wc -l)" -ne "$reps" ] && [ $t -lt 120 ]; do sleep 2; t=$((t+2)); done
  wait_for_endpoints "$reps" || die "pods not ready for $cid"

  info "warm-up ($WARMUP_REQUESTS requests), then settle ${SETTLE}s"
  run_ab "$WARMUP_REQUESTS" 0 "$RAW/${cid}_warmup.txt"
  sleep "$SETTLE"

  local r0; r0=$(restarts)
  sampler "$cid" & local spid=$!
  local start; start=$(date +%s)
  info "measuring for ${DURATION}s at concurrency $CONCURRENCY"
  run_ab 0 "$DURATION" "$RAW/${cid}.txt"
  local end; end=$(date +%s)
  sleep "$SAMPLE_INTERVAL"; kill "$spid" 2>/dev/null; wait "$spid" 2>/dev/null || true
  local r1; r1=$(restarts)
  kubectl -n "$APP_NS" get pods -l app=kro-app -o wide >"$RAW/${cid}_pods.txt"

  "$PY" load-testing/prom_window.py "$PROM" "$start" "$end" "$APP_NS" >"$RAW/${cid}_prom.json"
  "$PY" load-testing/record_result.py --run-id "$RUN_ID" --experiment "$exp" --config-id "$cid" \
    --ab "$RAW/${cid}.txt" --samples "$SAMPLES" --prom "$RAW/${cid}_prom.json" --out "$CSV" \
    --work-path "$WORK_PATH" --ab-mode "$AB_MODE" --replicas "$reps" --duration "$DURATION" \
    --cpu-request "$creq" --cpu-limit "$clim" --mem-request "$mreq" --mem-limit "$mlim" \
    --node-cpu "$NODE_CPU" --node-mem "$NODE_MEM" --start "$start" --end "$end" --restarts $((r1 - r0)) \
    || warn "could not record $cid - check $RAW/${cid}.txt"
}

for r in $REPLICAS_LIST; do
  run_config replica_scaling "$r" "$BASE_CPU_REQ" "$BASE_CPU_LIM" "$BASE_MEM_REQ" "$BASE_MEM_LIM"
done
if [ "$SKIP_PROFILES" != 1 ]; then
  for p in $PROFILES; do
    IFS=: read -r creq clim mreq mlim <<<"$p"
    run_config resource_profile "$PROFILE_REPLICAS" "$creq" "$clim" "$mreq" "$mlim"
  done
fi

info "restoring baseline deployment (k8s/app/02-deployment.yaml)"
kubectl apply -f k8s/app/02-deployment.yaml >/dev/null
ok "experiments finished - results in $CSV, raw output in $RAW"
echo "Next: make optimize   (or: python3 -m optimizer.engine)"
