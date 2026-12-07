#!/usr/bin/env bash
# Phase 10: integration & system test suite.
# Runs every test case against the REAL environment, saves the full output of
# each case to evidence/system_tests/<TC>.log and writes the testing report:
#   evidence/testing_report.csv  (tc_id, component, description, expected, actual, status, evidence)
# Status is PASS / FAIL, or SKIP when a prerequisite step has not been run yet.
. "$(dirname "$0")/lib.sh"
cd "$PROJECT_ROOT"
set +e   # a failing test case must not stop the suite

OUT="$EVIDENCE_DIR/system_tests"; mkdir -p "$OUT"
REPORT="$EVIDENCE_DIR/testing_report.csv"
echo "tc_id,component,description,expected,actual,status,evidence,timestamp" >"$REPORT"
PASS=0; FAIL=0; SKIP=0
IP=$(minikube ip 2>/dev/null)
APP="http://$IP:30080"; PROMU="http://$IP:30090"; GRAF="http://$IP:30300"

csvq() { local s="${1//\"/\'}"; s="${s//$'\n'/ }"; echo "\"${s:0:300}\""; }

# tc <id> <component> <description> <expected> <function>
# the function writes details to stdout (-> log), and its LAST line is the "actual" summary;
# return 0 = PASS, 1 = FAIL, 2 = SKIP
tc() {
  local id="$1" comp="$2" desc="$3" exp="$4" fn="$5" log="$OUT/$1.log" rc actual status
  info "$id $desc"
  { echo "# $id - $desc"; echo "# expected: $exp"; echo "# started: $(date -Iseconds)"; } >"$log"
  "$fn" >>"$log" 2>&1; rc=$?
  actual=$(grep -v '^\s*$' "$log" | tail -n 1)
  case $rc in 0) status=PASS; PASS=$((PASS+1)); ok "$id PASS - $actual";;
              2) status=SKIP; SKIP=$((SKIP+1)); warn "$id SKIP - $actual";;
              *) status=FAIL; FAIL=$((FAIL+1)); warn "$id FAIL - $actual";; esac
  echo "# status: $status" >>"$log"
  echo "$id,$(csvq "$comp"),$(csvq "$desc"),$(csvq "$exp"),$(csvq "$actual"),$status,evidence/system_tests/$id.log,$(date -Iseconds)" >>"$REPORT"
}

t01() { scripts/check_env.sh; local rc=$?; [ $rc -eq 0 ] && echo "all tools present" || echo "missing tools (see log)"; return $rc; }
t02() { python3 -m pytest -q 2>&1; local rc=${PIPESTATUS[0]}; return $rc; }
t03() { scripts/docker_test.sh; local rc=$?; [ $rc -eq 0 ] && echo "image built, container healthy, 8/8 endpoint checks, uid 10001" || echo "docker test failed"; return $rc; }
t04() {
  local rc=0
  for f in k8s/app k8s/qos/qos-demo.yaml monitoring/prometheus/prometheus.yaml monitoring/kube-state-metrics/kube-state-metrics.yaml monitoring/grafana/grafana.yaml; do
    kubectl apply --dry-run=server -f "$f" || rc=1
  done
  [ $rc -eq 0 ] && echo "API server accepted all manifests (dry-run=server)" || echo "validation errors (see log)"; return $rc
}
t05() {
  kubectl -n "$APP_NS" get deploy kro-app -o wide
  local d r; d=$(kubectl -n "$APP_NS" get deploy kro-app -o jsonpath='{.spec.replicas}'); r=$(kubectl -n "$APP_NS" get deploy kro-app -o jsonpath='{.status.readyReplicas}')
  echo "desired=$d ready=${r:-0}"; [ -n "$d" ] && [ "$d" = "${r:-0}" ]
}
t06() {
  kubectl -n "$APP_NS" get pods -l app=kro-app -o custom-columns=POD:.metadata.name,PHASE:.status.phase,READY:.status.containerStatuses[0].ready,QOS:.status.qosClass,RESTARTS:.status.containerStatuses[0].restartCount
  local bad; bad=$(kubectl -n "$APP_NS" get pods -l app=kro-app -o jsonpath='{range .items[*]}{.status.phase}/{.status.containerStatuses[0].ready}/{.status.qosClass}{"\n"}{end}' | grep -vc '^Running/true/Burstable$')
  echo "pods not Running+Ready+Burstable: $bad"; [ "$bad" -eq 0 ]
}
t07() {
  kubectl -n "$APP_NS" get endpoints kro-app -o wide
  local n d; n=$(kubectl -n "$APP_NS" get endpoints kro-app -o jsonpath='{.subsets[*].addresses[*].ip}' | wc -w); d=$(kubectl -n "$APP_NS" get deploy kro-app -o jsonpath='{.spec.replicas}')
  echo "service endpoints=$n replicas=$d"; [ "$n" -eq "$d" ]
}
t08() {
  local fail=0 code
  for spec in "/:200" "/health:200" "/ready:200" "/work?type=cpu&iterations=5000:200" "/work?type=memory&size_mb=10:200" \
              "/work?type=sleep&ms=20:200" "/work?type=cpu&iterations=abc:400" "/work?type=xyz:400" "/nope:404" "/metrics:200"; do
    code=$(curl -s -o /tmp/kro_tc_body -w '%{http_code}' "$APP${spec%:*}"); echo "${spec%:*} -> $code (want ${spec##*:}) $(head -c 150 /tmp/kro_tc_body)"
    [ "$code" = "${spec##*:}" ] || fail=1
  done
  [ $fail -eq 0 ] && echo "10/10 endpoint checks returned the expected status" || echo "some endpoint checks failed"; return $fail
}
t09() {
  local d; d=$(kubectl -n "$APP_NS" get deploy kro-app -o jsonpath='{.spec.replicas}')
  [ "${d:-0}" -lt 2 ] && { echo "needs >=2 replicas (have $d)"; return 2; }
  for i in $(seq 1 40); do curl -s "$APP/work?type=sleep&ms=1" | python3 -c "import sys,json;print(json.load(sys.stdin)['pod'])"; done | sort | uniq -c | tee /tmp/kro_lb
  local n; n=$(wc -l </tmp/kro_lb); echo "40 requests served by $n different pods (replicas=$d)"; [ "$n" -ge 2 ]
}
t10() {
  local victim d; victim=$(kubectl -n "$APP_NS" get pods -l app=kro-app -o jsonpath='{.items[0].metadata.name}'); d=$(kubectl -n "$APP_NS" get deploy kro-app -o jsonpath='{.spec.replicas}')
  kubectl -n "$APP_NS" delete pod "$victim" --wait=false; local s; s=$(date +%s)
  sleep 3; kubectl -n "$APP_NS" rollout status deployment/kro-app --timeout=120s; wait_for_endpoints "$d" "$APP_NS" kro-app 120
  kubectl -n "$APP_NS" get pods -l app=kro-app
  local r; r=$(kubectl -n "$APP_NS" get deploy kro-app -o jsonpath='{.status.readyReplicas}')
  echo "deleted $victim; ready replicas back to $r/$d in $(( $(date +%s) - s ))s"; [ "$r" = "$d" ]
}
t11() {
  kubectl -n "$APP_NS" top pods; local rc=$?
  kubectl top nodes
  [ $rc -eq 0 ] && echo "metrics-server returned CPU/memory for all app pods" || echo "kubectl top failed"; return $rc
}
t12() { python3 scripts/prom_targets.py "$PROMU"; local rc=$?; return $rc; }
t13() {
  local v; v=$(curl -s "$PROMU/api/v1/query" --data-urlencode 'query=count(count by (pod) (http_requests_total{namespace="kro"}))' | python3 -c "import sys,json;r=json.load(sys.stdin)['data']['result'];print(r[0]['value'][1] if r else 0)")
  local c; c=$(curl -s "$PROMU/api/v1/query" --data-urlencode 'query=count(container_cpu_usage_seconds_total{namespace="kro",container="app"})' | python3 -c "import sys,json;r=json.load(sys.stdin)['data']['result'];print(r[0]['value'][1] if r else 0)")
  echo "app metric series from $v pods; cAdvisor CPU series for $c containers"; [ "${v:-0}" != 0 ] && [ "${c:-0}" != 0 ]
}
t14() {
  local u p; u=$(kubectl -n "$MON_NS" get secret grafana-admin -o jsonpath='{.data.admin-user}' | base64 -d); p=$(kubectl -n "$MON_NS" get secret grafana-admin -o jsonpath='{.data.admin-password}' | base64 -d)
  curl -s "$GRAF/api/health"; echo
  local title; title=$(curl -s -u "$u:$p" "$GRAF/api/dashboards/uid/kro-overview" | python3 -c "import sys,json;d=json.load(sys.stdin);print(d['dashboard']['title'], '-', len(d['dashboard']['panels']), 'panels')" 2>/dev/null)
  local ds; ds=$(curl -s -u "$u:$p" "$GRAF/api/datasources/uid/prometheus/health" | python3 -c "import sys,json;print(json.load(sys.stdin).get('status'))" 2>/dev/null)
  echo "dashboard: ${title:-not found}; prometheus datasource health: ${ds:-unknown}"; [ -n "$title" ] && [ "$ds" = "OK" ]
}
t15() {
  local f="$EVIDENCE_DIR/qos/qos_classes.csv"
  [ -f "$f" ] || { echo "run scripts/qos_demo.sh first"; return 2; }
  cat "$f"
  local got; got=$(awk -F, 'NR>1{print $1"="$2}' "$f" | sort | tr '\n' ' ')
  echo "observed: $got"
  echo "$got" | grep -q "qos-guaranteed=Guaranteed" && echo "$got" | grep -q "qos-burstable=Burstable" && echo "$got" | grep -q "qos-besteffort=BestEffort"
}
t16() {
  local f=results/experiments.csv
  [ -f "$f" ] || { echo "run load-testing/run_experiments.sh first"; return 2; }
  python3 - "$f" <<'EOF'
import sys, pandas as pd
df = pd.read_csv(sys.argv[1])
r = df[df.experiment == "replica_scaling"].sort_values("end_epoch").drop_duplicates("replicas", keep="last")
print(r[["replicas", "requests_completed", "failed_requests", "rps", "time_per_request_ms", "p95_ms"]].to_string(index=False))
have = sorted(r.replicas.astype(int).tolist())
ok = all(x in have for x in (1, 2, 3, 5)) and r.requests_completed.min() > 0
print(f"replica configs measured: {have}; total completed requests {int(r.requests_completed.sum())}; failed {int(r.failed_requests.sum())}")
sys.exit(0 if ok else 1)
EOF
}
t17() {
  [ -f results/experiments.csv ] || { echo "no measured results yet"; return 2; }
  python3 -m optimizer.engine >/tmp/kro_opt 2>&1; local rc=$?; cat /tmp/kro_opt
  [ $rc -ne 0 ] && { echo "engine failed"; return 1; }
  local m; m=$(python3 -c "import json;d=json.load(open('reports/recommendations.json'));print(sum(r['basis']=='MEASURED' for r in d['recommendations']))")
  echo "engine produced $m measured recommendations (reports/recommendations.json)"; [ "$m" -ge 1 ]
}
t18() {
  command -v ansible-playbook >/dev/null || { echo "ansible not installed"; return 2; }
  (cd ansible && for p in playbooks/*.yml; do ansible-playbook --syntax-check "$p" || exit 1; done); local rc=$?
  [ $rc -eq 0 ] && echo "all playbooks pass --syntax-check" || echo "syntax errors"; return $rc
}
t19() {
  command -v ansible-playbook >/dev/null || { echo "ansible not installed"; return 2; }
  (cd ansible && ansible-playbook playbooks/05_verify.yml) | tee /tmp/kro_ans; local rc=${PIPESTATUS[0]}
  echo "verify playbook: $(grep -E 'localhost +:' /tmp/kro_ans | tr -s ' ')"; return $rc
}
t20() {
  command -v ansible-playbook >/dev/null || { echo "ansible not installed"; return 2; }
  (cd ansible && ansible-playbook playbooks/03_deploy_app.yml >/dev/null && ansible-playbook playbooks/03_deploy_app.yml) | tee /tmp/kro_idem
  local recap; recap=$(grep -E 'localhost +:' /tmp/kro_idem | tr -s ' ')
  echo "second run recap: $recap"; echo "$recap" | grep -q "changed=0 " && echo "$recap" | grep -q "failed=0 "
}

tc TC01 Environment   "All prerequisite tools installed"                 "every tool found, docker daemon reachable"      t01
tc TC02 Application   "Unit and component tests (pytest)"                "all tests pass"                                 t02
tc TC03 Docker        "Build image and run container"                    "healthy container, endpoints OK, non-root"      t03
tc TC04 Kubernetes    "Manifests validated by the API server"            "dry-run=server succeeds for all manifests"      t04
tc TC05 Kubernetes    "Deployment rollout"                               "ready replicas == desired replicas"             t05
tc TC06 Kubernetes    "Pod health and QoS class"                         "all pods Running, Ready, QoS Burstable"         t06
tc TC07 Kubernetes    "Service endpoints"                                "one endpoint per ready pod"                     t07
tc TC08 Application   "API endpoints through the NodePort Service"       "expected HTTP status for every endpoint"        t08
tc TC09 Kubernetes    "Service load-balances across replicas"            "requests answered by >=2 different pods"        t09
tc TC10 Kubernetes    "Self-healing after pod deletion"                  "Deployment restores the replica count"          t10
tc TC11 Monitoring    "Metrics Server"                                   "kubectl top returns CPU and memory"             t11
tc TC12 Monitoring    "Prometheus scrape targets"                        "all 4 jobs have healthy targets"                t12
tc TC13 Monitoring    "Prometheus stores app and container metrics"      "series exist for app and cAdvisor metrics"      t13
tc TC14 Monitoring    "Grafana dashboard and datasource"                 "dashboard provisioned, datasource OK"           t14
tc TC15 QoS           "QoS classes assigned as designed"                 "Guaranteed / Burstable / BestEffort"            t15
tc TC16 Performance   "Load tests for 1, 2, 3, 5 replicas recorded"      "a measured row for every replica count"         t16
tc TC17 Optimizer     "Recommendation engine on measured data"           ">=1 MEASURED recommendation generated"          t17
tc TC18 Ansible       "Playbook syntax"                                  "all playbooks pass --syntax-check"              t18
tc TC19 Ansible       "Verification playbook"                            "playbook completes with failed=0"               t19
tc TC20 Ansible       "Idempotency of deploy playbook"                   "second run reports changed=0"                   t20

echo
info "PASS=$PASS FAIL=$FAIL SKIP=$SKIP  ->  $REPORT"
[ "$FAIL" -eq 0 ]
