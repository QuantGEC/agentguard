# Multi-stage Dockerfile for AgentGuard control plane
# Stage 1: Builder — install dependencies in an isolated layer
# Stage 2: Runtime — minimal image, non-root user, no build tools

# ---------------------------------------------------------------------------
# Builder stage
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS builder

WORKDIR /build

# Install build tools only in this stage
RUN pip install --upgrade pip hatchling

# Copy dependency manifests first for better layer caching
COPY pyproject.toml README.md ./
COPY src/ ./src/

# Install the project and all runtime dependencies into /build/venv
RUN python -m venv /build/venv && \
    /build/venv/bin/pip install --upgrade pip && \
    /build/venv/bin/pip install -e ".[dev]" --no-cache-dir

# ---------------------------------------------------------------------------
# Runtime stage
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS runtime

# Security: run as a non-root user
RUN groupadd --gid 1001 agentguard && \
    useradd --uid 1001 --gid agentguard --no-create-home agentguard

WORKDIR /app

# Copy the installed virtualenv from the builder
COPY --from=builder /build/venv /app/venv

# Copy application source only — no tests, no tooling
COPY src/ ./src/
COPY policies/ ./policies/

# OPA binary (copied from a pre-downloaded layer in CI; for local builds,
# set OPA_URL build arg or mount the binary at runtime)
# In production, OPA runs as a sidecar container.

# Adjust PATH to use the venv
ENV PATH="/app/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    # Default to development; override in production deployments
    AGENTGUARD_ENV=development

# Switch to non-root user
USER agentguard

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"

CMD ["uvicorn", "agentguard.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
