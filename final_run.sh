#!/usr/bin/env bash
# Final run: start the cluster, re-run all 20 system tests, rebuild the Word report + PDF, stop.
# Everything is also saved to evidence/final_run.log so Claude can check it afterwards.
cd "$(dirname "$0")"
[ -f .venv/bin/activate ] && . .venv/bin/activate
exec > >(tee evidence/final_run.log) 2>&1

echo ">>> 1/5  Installing LibreOffice for the PDF (asks for your password once; skipped if already installed)"
command -v soffice >/dev/null 2>&1 || sudo apt install -y libreoffice-writer python3-uno

echo ">>> 2/5  Starting Kubernetes and the monitoring stack"
./demo_start.sh || { echo "Could not start - see messages above"; exit 1; }

echo ">>> 3/5  Running all 20 system tests (about 5 minutes)"
./scripts/system_test.sh

echo ">>> 4/5  Rebuilding the Word report and PDF from the fresh results"
python3 docs/build_docs.py

echo ">>> 5/5  Stopping Kubernetes (everything is kept for next time)"
minikube stop

echo
echo "================ DONE ================"
grep -E "PASS=|wrote " evidence/final_run.log
echo "Tell Claude 'done' - it will check evidence/final_run.log"
