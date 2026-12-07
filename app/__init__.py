"""Flask application factory."""
import logging
import time

from flask import Flask, g, jsonify, request
from werkzeug.exceptions import HTTPException

from .config import Config
from .logging_config import configure_logging
from .metrics import AppMetrics
from .workload import ValidationError

log = logging.getLogger("app")

# Known routes are used as the metric label; anything else becomes "other"
# so random URLs cannot create unlimited Prometheus time series.
KNOWN_ENDPOINTS = {"/", "/work", "/metrics", "/health", "/ready"}


def create_app(config_object=Config, overrides: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_object)
    if overrides:
        app.config.update(overrides)

    configure_logging(app.config["LOG_LEVEL"])
    app.extensions["metrics"] = AppMetrics(app.config["APP_NAME"], app.config["APP_VERSION"],
                                           app.config["POD_NAME"])

    from .routes import bp
    app.register_blueprint(bp)
    _register_hooks(app)
    _register_error_handlers(app)

    app.extensions["ready"] = True
    log.info("application started", extra={"fields": {
        "app": app.config["APP_NAME"], "version": app.config["APP_VERSION"], "pod": app.config["POD_NAME"]}})
    return app


def _endpoint_label() -> str:
    return request.path if request.path in KNOWN_ENDPOINTS else "other"


def _register_hooks(app: Flask) -> None:
    @app.before_request
    def _start_timer():
        g.start = time.perf_counter()
        app.extensions["metrics"].in_flight.inc()

    @app.after_request
    def _record(response):
        m = app.extensions["metrics"]
        elapsed = time.perf_counter() - g.get("start", time.perf_counter())
        endpoint = _endpoint_label()
        m.requests_total.inc(method=request.method, endpoint=endpoint, status=str(response.status_code))
        m.request_duration.observe(elapsed, method=request.method, endpoint=endpoint)
        if endpoint not in ("/metrics", "/health", "/ready"):  # keep probe noise out of logs
            log.info("request", extra={"fields": {
                "method": request.method, "path": request.path, "status": response.status_code,
                "duration_ms": round(elapsed * 1000, 3)}})
        return response

    @app.teardown_request
    def _done(_exc):
        app.extensions["metrics"].in_flight.dec()


def _register_error_handlers(app: Flask) -> None:
    @app.errorhandler(ValidationError)
    def _bad_request(err):
        return jsonify({"error": "bad_request", "message": str(err)}), 400

    @app.errorhandler(HTTPException)
    def _http_error(err):
        return jsonify({"error": err.name.lower().replace(" ", "_"), "message": err.description}), err.code

    @app.errorhandler(MemoryError)
    def _oom(_err):
        log.error("memory allocation failed")
        return jsonify({"error": "insufficient_memory", "message": "could not allocate requested memory"}), 503

    @app.errorhandler(Exception)
    def _unexpected(err):
        log.exception("unhandled error")
        return jsonify({"error": "internal_error", "message": "unexpected server error"}), 500
