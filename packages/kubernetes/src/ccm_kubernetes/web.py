"""Process health and request correlation shared by the tutorial services."""

import json
import logging
import re
import socket
import time
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from ccm_kubernetes.lab import check_probe
from ccm_kubernetes.metrics import Metrics
from ccm_kubernetes.settings import Settings

logger = logging.getLogger("ccm.kubernetes")


def configure_app(app: FastAPI, settings: Settings | None = None) -> Metrics:
    settings = settings or Settings()
    instance = socket.gethostname()
    metrics = Metrics()
    app.state.metrics = metrics

    @app.get("/metrics", include_in_schema=False)
    def expose_metrics() -> Response:
        return Response(generate_latest(metrics.registry), media_type=CONTENT_TYPE_LATEST)

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict[str, str]:
        # Liveness is process-local: restarting the app cannot repair Redis.
        check_probe(settings, "unhealthy")
        return {"status": "alive", "instance": instance}

    @app.middleware("http")
    async def correlate(request: Request, call_next: Callable):
        candidate = request.headers.get("x-request-id", "")
        request_id = candidate if re.fullmatch(r"[A-Za-z0-9._-]{1,100}", candidate) else uuid4().hex
        request.state.request_id = request_id
        # Health probes and scrapes must not inflate user request rates/latencies.
        observed = request.url.path.rstrip("/") not in {"/metrics", "/healthz", "/health/ready"}
        started = time.monotonic()
        response = None
        if observed:
            metrics.in_progress.inc()
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = request_id
            response.headers["X-Instance"] = instance
            response.headers["X-App-Build"] = settings.build_label
            if settings.enable_lab_controls or settings.close_connections:
                # Make each lab request select an endpoint again. Otherwise an
                # existing keep-alive connection can keep using an unready Pod.
                response.headers["Connection"] = "close"
            return response
        finally:
            if observed:
                duration = time.monotonic() - started
                route = getattr(request.scope.get("route"), "path", "unmatched")
                method = request.method if request.method in {
                    "GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS",
                } else "OTHER"
                status = response.status_code if response is not None else 500
                metrics.in_progress.dec()
                metrics.requests.labels(method, route, str(status)).inc()
                metrics.duration.labels(method, route).observe(duration)
                logger.info(json.dumps({
                    "timestamp": datetime.now(UTC).isoformat(),
                    "service": app.title,
                    "build": settings.build_label,
                    "instance": instance,
                    "request_id": request_id,
                    "case_id": getattr(request.state, "case_id", None),
                    "method": method,
                    "route": route,
                    "status": status,
                    "duration_ms": round(duration * 1000, 2),
                }))

    return metrics
