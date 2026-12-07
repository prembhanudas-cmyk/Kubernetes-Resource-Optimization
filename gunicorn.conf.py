"""Gunicorn settings (production WSGI server).

One worker process per container with several threads:
  * Kubernetes already gives us horizontal scaling (replicas), so each pod
    stays small and its CPU limit maps cleanly onto one Python process.
  * In-process Prometheus metrics stay correct (no per-worker split).
Override any value with environment variables, e.g. GUNICORN_THREADS=8.
"""
import os

bind = f"0.0.0.0:{os.getenv('PORT', '8080')}"
workers = int(os.getenv("GUNICORN_WORKERS", "1"))
threads = int(os.getenv("GUNICORN_THREADS", "4"))
worker_class = "gthread"
timeout = int(os.getenv("GUNICORN_TIMEOUT", "60"))
graceful_timeout = 20          # finish in-flight requests on SIGTERM (pod shutdown)
keepalive = 5
accesslog = None               # the app logs requests itself, in JSON
errorlog = "-"
loglevel = os.getenv("LOG_LEVEL", "info").lower()
worker_tmp_dir = "/dev/shm"    # avoids slow disk heartbeats inside containers
