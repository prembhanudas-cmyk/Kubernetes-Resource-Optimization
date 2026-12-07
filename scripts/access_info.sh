#!/usr/bin/env bash
# Print URLs of every component and the Grafana login.
. "$(dirname "$0")/lib.sh"
require kubectl minikube
echo "Application : $(app_url)"
echo "Prometheus  : $(prometheus_url)   (Status -> Targets)"
echo "Grafana     : $(grafana_url)"
if kubectl -n "$MON_NS" get secret grafana-admin >/dev/null 2>&1; then
  echo "  user      : $(kubectl -n "$MON_NS" get secret grafana-admin -o jsonpath='{.data.admin-user}' | base64 -d)"
  echo "  password  : $(kubectl -n "$MON_NS" get secret grafana-admin -o jsonpath='{.data.admin-password}' | base64 -d)"
fi
echo
echo "If the minikube IP is not reachable from your machine (e.g. macOS/Windows docker driver), use:"
echo "  kubectl -n $MON_NS port-forward svc/grafana 3000:3000     -> http://localhost:3000"
echo "  kubectl -n $MON_NS port-forward svc/prometheus 9090:9090  -> http://localhost:9090"
