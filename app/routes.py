"""HTTP endpoints."""
import logging
import time

from flask import Blueprint, Response, current_app, jsonify, request

from .workload import ValidationError, cpu_work, memory_work, parse_int, sleep_work

bp = Blueprint("api", __name__)
log = logging.getLogger("app.routes")

WORK_TYPES = ("cpu", "memory", "sleep")


@bp.get("/")
def home():
    cfg = current_app.config
    m = current_app.extensions["metrics"]
    return jsonify({
        "service": cfg["APP_NAME"],
        "version": cfg["APP_VERSION"],
        "environment": cfg["ENVIRONMENT"],
        "pod": cfg["POD_NAME"],
        "namespace": cfg["POD_NAMESPACE"],
        "node": cfg["NODE_NAME"],
        "uptime_seconds": round(time.time() - m.start_time, 2),
        "endpoints": {
            "/": "service information",
            "/work?type=cpu&iterations=N": "CPU-bound workload (SHA-256 hashing)",
            "/work?type=memory&size_mb=N&hold_ms=N": "memory allocation workload",
            "/work?type=sleep&ms=N": "I/O-like waiting workload",
            "/metrics": "Prometheus metrics",
            "/health": "liveness check",
            "/ready": "readiness check",
        },
    })


@bp.get("/work")
def work():
    cfg = current_app.config
    m = current_app.extensions["metrics"]
    work_type = request.args.get("type", "cpu").lower()
    if work_type not in WORK_TYPES:
        raise ValidationError(f"'type' must be one of {', '.join(WORK_TYPES)}, got {work_type!r}")

    started = time.perf_counter()
    if work_type == "cpu":
        n = parse_int(request.args, "iterations", cfg["DEFAULT_CPU_ITERATIONS"], 1, cfg["MAX_CPU_ITERATIONS"])
        result = cpu_work(n)
    elif work_type == "memory":
        size = parse_int(request.args, "size_mb", cfg["DEFAULT_MEMORY_MB"], 1, cfg["MAX_MEMORY_MB"])
        hold = parse_int(request.args, "hold_ms", 50, 0, cfg["MAX_SLEEP_MS"])
        result = memory_work(size, hold)
    else:
        ms = parse_int(request.args, "ms", cfg["DEFAULT_SLEEP_MS"], 0, cfg["MAX_SLEEP_MS"])
        result = sleep_work(ms)
    elapsed = time.perf_counter() - started

    m.work_total.inc(type=work_type)
    m.work_duration.observe(elapsed, type=work_type)
    return jsonify({
        "type": work_type,
        "pod": cfg["POD_NAME"],
        "duration_ms": round(elapsed * 1000, 3),
        **result,
    })


@bp.get("/metrics")
def metrics():
    m = current_app.extensions["metrics"]
    return Response(m.render(), mimetype="text/plain; version=0.0.4; charset=utf-8")


@bp.get("/health")
def health():
    """Liveness: the process is up and able to answer HTTP."""
    return jsonify({"status": "ok"})


@bp.get("/ready")
def ready():
    """Readiness: the app has finished start-up and can take traffic."""
    if not current_app.extensions.get("ready", False):
        return jsonify({"status": "starting"}), 503
    return jsonify({"status": "ready", "pod": current_app.config["POD_NAME"]})
