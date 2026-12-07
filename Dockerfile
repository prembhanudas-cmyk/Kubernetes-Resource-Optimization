# ---------------------------------------------------------------------------
# Stage 1 - builder: install Python dependencies into an isolated virtualenv
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# ---------------------------------------------------------------------------
# Stage 2 - runtime: only the venv + application code, running as non-root
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS runtime

LABEL org.opencontainers.image.title="k8s-resource-optimizer-app" \
      org.opencontainers.image.description="Flask workload app for the Kubernetes Resource Optimization Platform" \
      org.opencontainers.image.version="1.0.0"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    PORT=8080

# Dedicated unprivileged user (UID 10001) - never run the app as root.
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

COPY --from=builder /opt/venv /opt/venv
WORKDIR /srv
COPY --chown=app:app app/ ./app/
COPY --chown=app:app wsgi.py gunicorn.conf.py ./

USER 10001
EXPOSE 8080

# Docker-level health check (Kubernetes uses its own probes from deployment.yaml).
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=2).status == 200 else 1)"

# exec form: gunicorn is PID 1 and receives SIGTERM directly for graceful shutdown.
CMD ["gunicorn", "--config", "gunicorn.conf.py", "wsgi:app"]
