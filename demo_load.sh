#!/usr/bin/env bash
# Sends heavy traffic to the app for 40 seconds so the Grafana graphs move live.
IP=$(minikube ip)
echo "Sending load for 40 seconds - watch Grafana now..."
ab -l -t 40 -n 1000000 -c 20 "http://$IP:30080/work?type=cpu&iterations=20000" | grep -E "Complete requests|Failed requests|Requests per second|Time per request:.*\(mean\)$"
