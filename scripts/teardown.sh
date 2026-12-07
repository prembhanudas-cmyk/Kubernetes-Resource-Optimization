#!/usr/bin/env bash
# Remove everything this project created. Use --stop to also stop minikube,
# --delete to delete the minikube cluster completely.
. "$(dirname "$0")/lib.sh"
require kubectl
for ns in qos-demo "$APP_NS" "$MON_NS"; do
  kubectl delete namespace "$ns" --ignore-not-found --wait=true
done
kubectl delete clusterrole,clusterrolebinding kro-prometheus kro-kube-state-metrics --ignore-not-found
case "${1:-}" in
  --stop)   minikube stop ;;
  --delete) minikube delete ;;
esac
ok "teardown complete"
