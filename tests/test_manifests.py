"""Static checks on the Kubernetes / monitoring / Ansible YAML.

These catch structural mistakes before you touch a cluster. Server-side
validation still happens when you run `kubectl apply --dry-run=server`
(done by scripts/system_test.sh and the Ansible verify playbook).
"""
import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent


def docs(path):
    return [d for d in yaml.safe_load_all(Path(path).read_text()) if d]


def all_k8s_docs():
    out = []
    for p in sorted((ROOT / "k8s").rglob("*.yaml")) + sorted((ROOT / "monitoring").rglob("*.yaml")):
        out.extend((p.relative_to(ROOT).as_posix(), d) for d in docs(p))
    return out


def qos_class(pod_spec):
    """Kubernetes QoS rules (single-container pods), re-implemented for testing."""
    reqs, lims = {}, {}
    for c in pod_spec["containers"]:
        r = c.get("resources", {})
        reqs.update(r.get("requests", {}))
        lims.update(r.get("limits", {}))
    if not reqs and not lims:
        return "BestEffort"
    effective_req = {**lims, **reqs}  # a missing request defaults to the limit
    if all(k in lims for k in ("cpu", "memory")) and all(effective_req[k] == lims[k] for k in ("cpu", "memory")):
        return "Guaranteed"
    return "Burstable"


def test_every_doc_has_basic_fields():
    for path, d in all_k8s_docs():
        assert {"apiVersion", "kind", "metadata"} <= d.keys(), path
        assert d["metadata"].get("name"), path
        if d["kind"] not in ("Namespace", "ClusterRole", "ClusterRoleBinding"):
            assert d["metadata"].get("namespace"), f"{path}: {d['kind']} without namespace"


def test_deployments_well_formed():
    deps = [(p, d) for p, d in all_k8s_docs() if d["kind"] == "Deployment"]
    assert len(deps) >= 8
    for path, d in deps:
        sel = d["spec"]["selector"]["matchLabels"]
        labels = d["spec"]["template"]["metadata"]["labels"]
        assert sel.items() <= labels.items(), f"{path}: selector does not match template labels"
        for c in d["spec"]["template"]["spec"]["containers"]:
            assert ":" in c["image"] and not c["image"].endswith(":latest"), f"{path}: pin image tags"
            assert "readinessProbe" in c, f"{path}/{c['name']}: readinessProbe missing"


def test_main_app_deployment():
    d = docs(ROOT / "k8s/app/02-deployment.yaml")[0]
    pod = d["spec"]["template"]["spec"]
    c = pod["containers"][0]
    assert c["resources"]["requests"] == {"cpu": "100m", "memory": "64Mi"}
    assert c["resources"]["limits"] == {"cpu": "500m", "memory": "256Mi"}
    assert {"livenessProbe", "readinessProbe", "startupProbe"} <= c.keys()
    assert c["securityContext"]["readOnlyRootFilesystem"] is True
    assert c["securityContext"]["allowPrivilegeEscalation"] is False
    assert pod["securityContext"]["runAsNonRoot"] is True
    assert qos_class(pod) == "Burstable"
    ann = d["spec"]["template"]["metadata"]["annotations"]
    assert ann["prometheus.io/scrape"] == "true" and ann["prometheus.io/port"] == "8080"
    env_names = {e["name"] for e in c["env"]}
    assert {"POD_NAME", "POD_NAMESPACE", "NODE_NAME"} <= env_names


def test_service_targets_app_pods():
    svc = docs(ROOT / "k8s/app/03-service.yaml")[0]
    dep = docs(ROOT / "k8s/app/02-deployment.yaml")[0]
    assert svc["spec"]["selector"].items() <= dep["spec"]["template"]["metadata"]["labels"].items()
    assert svc["spec"]["ports"][0]["nodePort"] == 30080


def test_configmap_keys_are_read_by_app():
    cm = docs(ROOT / "k8s/app/01-configmap.yaml")[0]
    src = (ROOT / "app/config.py").read_text() + (ROOT / "gunicorn.conf.py").read_text()
    for key in cm["data"]:
        assert f'"{key}"' in src, f"ConfigMap key {key} is not used by the application"


@pytest.mark.parametrize("name, expected", [
    ("qos-guaranteed", "Guaranteed"), ("qos-burstable", "Burstable"),
    ("qos-besteffort", "BestEffort"), ("qos-memlimit", "Burstable")])
def test_qos_demo_classes(name, expected):
    dep = next(d for d in docs(ROOT / "k8s/qos/qos-demo.yaml") if d["metadata"]["name"] == name)
    assert qos_class(dep["spec"]["template"]["spec"]) == expected


def test_prometheus_config_has_required_jobs():
    cm = next(d for d in docs(ROOT / "monitoring/prometheus/prometheus.yaml") if d["kind"] == "ConfigMap")
    cfg = yaml.safe_load(cm["data"]["prometheus.yml"])
    jobs = {j["job_name"] for j in cfg["scrape_configs"]}
    assert jobs == {"prometheus", "kro-app-pods", "kubernetes-cadvisor", "kube-state-metrics"}


def test_grafana_dashboard_uses_provisioned_datasource():
    ds = next(d for d in docs(ROOT / "monitoring/grafana/grafana.yaml") if d["metadata"]["name"] == "grafana-datasources")
    uid = yaml.safe_load(ds["data"]["datasources.yaml"])["datasources"][0]["uid"]
    dash = json.loads((ROOT / "monitoring/grafana/kro-dashboard.json").read_text())
    panels = [p for p in dash["panels"] if p["type"] != "row"]
    assert len(panels) >= 14
    for p in panels:
        assert p["datasource"]["uid"] == uid
        for t in p["targets"]:
            assert t["expr"].count("(") == t["expr"].count(")"), t["expr"]


def test_no_hardcoded_secrets():
    texts = [p.read_text() for p in ROOT.rglob("*") if p.is_file()
             and p.suffix in (".yaml", ".yml", ".py", ".sh", ".cfg", ".ini", ".j2")
             and "tests" not in p.parts]
    for t in texts:
        assert "GF_SECURITY_ADMIN_PASSWORD\n              value:" not in t
        assert "admin-password: " not in t


def test_ansible_yaml_parses():
    files = list((ROOT / "ansible").rglob("*.yml"))
    assert files, "no ansible files"
    for f in files:
        data = yaml.safe_load(f.read_text())
        if "playbooks" in f.parts and f.name != "site.yml":
            assert isinstance(data, list) and all("hosts" in play and "tasks" in play for play in data), f
