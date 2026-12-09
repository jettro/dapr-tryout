# Single image containing the whole uv workspace. Each Kubernetes Deployment
# selects which service to run via its command (e.g. `ccm-frontend`).
#
# Build from the repository root:
#   docker build -f docker/Dockerfile -t ccm:dev .
FROM python:3.12-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH="/app/.venv/bin:$PATH"

# uv provides fast, reproducible installs from the workspace lock file.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app

# 1) Install third-party dependencies first (cached across code changes).
COPY pyproject.toml uv.lock ./
COPY packages/common/pyproject.toml packages/common/pyproject.toml
COPY packages/agent/pyproject.toml packages/agent/pyproject.toml
COPY packages/api/pyproject.toml packages/api/pyproject.toml
COPY packages/case_service/pyproject.toml packages/case_service/pyproject.toml
COPY packages/frontend/pyproject.toml packages/frontend/pyproject.toml
COPY packages/mail_ingestion/pyproject.toml packages/mail_ingestion/pyproject.toml
COPY packages/kubernetes/pyproject.toml packages/kubernetes/pyproject.toml
RUN uv sync --frozen --no-dev --no-install-workspace

# 2) Copy the workspace source and install the local packages.
COPY packages ./packages
COPY scripts/tutorial-traffic.py scripts/tutorial-records.py /app/
COPY README.md ./README.md
RUN uv sync --frozen --no-dev

# Run as a non-root user.
RUN useradd --create-home --uid 10001 appuser && chown -R appuser:appuser /app
USER appuser

ARG TUTORIAL_BUILD_LABEL=local
ENV K8S_BUILD_LABEL=${TUTORIAL_BUILD_LABEL}

EXPOSE 8000

# Overridden per service by the Helm chart. Defaults to the frontend.
CMD ["ccm-frontend"]
