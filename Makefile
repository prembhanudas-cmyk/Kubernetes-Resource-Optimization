# Kubernetes Resource Optimization Platform - one command per project step.
# Run `make help` to list targets.
SHELL := /bin/bash
PY ?= python3

.PHONY: help venv test env cluster docker-test image deploy monitoring qos urls loadtest \
        optimize system-test docs ansible ansible-verify all teardown destroy dashboard

help:  ## list targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-14s %s\n", $$1, $$2}'

venv:  ## create .venv and install host tool packages (pandas, matplotlib, python-docx, pytest...)
	$(PY) -m venv .venv && .venv/bin/pip install -r requirements-tools.txt
	@echo "Now run: source .venv/bin/activate"

test:  ## unit/component tests (no cluster needed)
	$(PY) -m pytest

env:  ## check all prerequisites
	./scripts/check_env.sh

cluster:  ## start minikube + metrics-server
	./scripts/setup_minikube.sh

docker-test:  ## Phase 3: build & verify the image with the host Docker daemon
	./scripts/docker_test.sh

image:  ## build the image inside minikube
	./scripts/build_image.sh

deploy:  ## Phase 4: deploy the app to Kubernetes
	./scripts/deploy_app.sh

monitoring:  ## Phase 6: Prometheus, kube-state-metrics, Grafana
	./scripts/deploy_monitoring.sh

dashboard:  ## regenerate the Grafana dashboard JSON
	$(PY) monitoring/grafana/build_dashboard.py

qos:  ## Phase 5: QoS classes + OOM demonstration
	./scripts/qos_demo.sh

urls:  ## print URLs and the Grafana login
	./scripts/access_info.sh

loadtest:  ## Phase 7: load tests for 1/2/3/5 replicas + CPU profiles (~15 min)
	./load-testing/run_experiments.sh

optimize:  ## Phase 8: recommendations from measured results
	$(PY) -m optimizer.engine

system-test:  ## Phase 10: run all test cases, write evidence/testing_report.csv
	./scripts/system_test.sh

docs:  ## Phase 11: generate the Word (and PDF) documentation from the real results
	$(PY) docs/build_docs.py

ansible:  ## Phase 9: full Ansible pipeline (env -> cluster -> image -> app -> monitoring -> verify)
	cd ansible && ansible-playbook playbooks/site.yml

ansible-verify:  ## Ansible verification playbook only
	cd ansible && ansible-playbook playbooks/05_verify.yml

all: env cluster docker-test image deploy monitoring qos loadtest optimize system-test docs  ## everything, in order

teardown:  ## delete project namespaces (keeps minikube)
	./scripts/teardown.sh

destroy:  ## delete project resources AND the minikube cluster
	./scripts/teardown.sh --delete
