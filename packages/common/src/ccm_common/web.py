"""Small FastAPI helpers shared by the HTTP services."""

from __future__ import annotations

from fastapi import FastAPI


def add_health_routes(app: FastAPI) -> None:
    """Add Dapr-friendly health/readiness endpoints."""

    @app.get("/healthz", tags=["health"])
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/ready", tags=["health"])
    def ready() -> dict[str, str]:
        return {"status": "ready"}
