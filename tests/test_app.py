"""Unit/functional tests for the Flask application (run: pytest -q)."""
import re
import threading

import pytest

from app import create_app
from app.metrics import Counter, Histogram


@pytest.fixture()
def client():
    app = create_app(overrides={"TESTING": True, "MAX_CPU_ITERATIONS": 100_000, "MAX_MEMORY_MB": 32})
    return app.test_client()


def test_home_lists_endpoints(client):
    r = client.get("/")
    assert r.status_code == 200
    body = r.get_json()
    assert body["service"]
    assert "/work?type=cpu&iterations=N" in body["endpoints"]


def test_health_and_ready(client):
    assert client.get("/health").get_json() == {"status": "ok"}
    r = client.get("/ready")
    assert r.status_code == 200 and r.get_json()["status"] == "ready"


def test_ready_returns_503_when_not_ready():
    app = create_app()
    app.extensions["ready"] = False
    r = app.test_client().get("/ready")
    assert r.status_code == 503


def test_cpu_work_is_deterministic(client):
    a = client.get("/work?type=cpu&iterations=1000").get_json()
    b = client.get("/work?type=cpu&iterations=1000").get_json()
    assert a["result"] == b["result"]
    assert a["iterations"] == 1000 and a["duration_ms"] >= 0


def test_cpu_work_takes_longer_with_more_iterations(client):
    small = client.get("/work?type=cpu&iterations=100").get_json()["duration_ms"]
    big = client.get("/work?type=cpu&iterations=100000").get_json()["duration_ms"]
    assert big > small


def test_memory_and_sleep_work(client):
    r = client.get("/work?type=memory&size_mb=8&hold_ms=0")
    assert r.status_code == 200 and r.get_json()["allocated_mb"] == 8
    r = client.get("/work?type=sleep&ms=20")
    assert r.status_code == 200 and r.get_json()["duration_ms"] >= 20


@pytest.mark.parametrize("query, fragment", [
    ("type=gpu", "'type' must be one of"),
    ("type=cpu&iterations=abc", "must be an integer"),
    ("type=cpu&iterations=0", "between 1 and"),
    ("type=cpu&iterations=100001", "between 1 and 100000"),
    ("type=memory&size_mb=33", "between 1 and 32"),
    ("type=sleep&ms=-5", "between 0 and"),
])
def test_input_validation(client, query, fragment):
    r = client.get(f"/work?{query}")
    assert r.status_code == 400
    assert fragment in r.get_json()["message"]


def test_unknown_route_is_json_404(client):
    r = client.get("/does-not-exist")
    assert r.status_code == 404 and r.get_json()["error"] == "not_found"


def test_method_not_allowed(client):
    assert client.post("/work").status_code == 405


def test_metrics_exposition_format(client):
    client.get("/work?type=cpu&iterations=10")
    client.get("/work?type=bad")
    client.get("/nope")
    text = client.get("/metrics").get_data(as_text=True)
    assert "# TYPE http_requests_total counter" in text
    assert 'http_requests_total{method="GET",endpoint="/work",status="200"} 1' in text
    assert 'http_requests_total{method="GET",endpoint="/work",status="400"} 1' in text
    # unknown paths are collapsed into one label value (bounded cardinality)
    assert 'endpoint="other",status="404"' in text
    assert re.search(r'http_request_duration_seconds_bucket\{method="GET",endpoint="/work",le="\+Inf"\} 2', text)
    assert 'app_work_operations_total{type="cpu"} 1' in text
    assert re.search(r"^process_resident_memory_bytes \d+", text, re.M)
    # every non-comment line must be "name{labels} value"
    for line in text.strip().splitlines():
        if not line.startswith("#"):
            assert re.match(r'^[a-zA-Z_:][a-zA-Z0-9_:]*(\{.*\})? [-+0-9.eInf]+$', line), line


def test_counter_thread_safety():
    c = Counter("t_total", "t", ("k",))

    def bump():
        for _ in range(10_000):
            c.inc(k="a")

    threads = [threading.Thread(target=bump) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert c.get(k="a") == 80_000


def test_histogram_buckets_are_cumulative():
    h = Histogram("h_seconds", "h", buckets=(0.1, 1.0))
    for v in (0.05, 0.5, 5):
        h.observe(v)
    out = "\n".join(h.render())
    assert 'h_seconds_bucket{le="0.1"} 1' in out
    assert 'h_seconds_bucket{le="1"} 2' in out
    assert 'h_seconds_bucket{le="+Inf"} 3' in out
    assert "h_seconds_count 3" in out


def test_counter_rejects_wrong_labels_and_negative():
    c = Counter("x_total", "x", ("a",))
    with pytest.raises(ValueError):
        c.inc(b="1")
    with pytest.raises(ValueError):
        c.inc(-1, a="1")
