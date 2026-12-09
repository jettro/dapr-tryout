"""Foreground case processing: persistence is shared, execution is not durable."""

from contextlib import asynccontextmanager

import httpx
from ccm_common.models import (
    Case,
    CaseCreate,
    CasePriority,
    CaseStatus,
    IntakeEvent,
    TriageResult,
)
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from prometheus_client import Counter
from pydantic import ValidationError
from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry

from ccm_kubernetes.lab import check_probe, lab_session
from ccm_kubernetes.repository import CaseRepository
from ccm_kubernetes.settings import Settings
from ccm_kubernetes.web import configure_app


def create_app(
    settings: Settings | None = None,
    *,
    redis_client: Redis | None = None,
    triage_client: httpx.Client | None = None,
) -> FastAPI:
    settings = settings or Settings()
    store = redis_client if redis_client is not None else Redis.from_url(
        settings.redis_url, socket_connect_timeout=1, socket_timeout=1,
        retry=Retry(NoBackoff(), 0),
    )
    client = triage_client if triage_client is not None else httpx.Client(
        base_url=settings.triage_url, timeout=settings.triage_timeout_seconds,
    )
    repo = CaseRepository(store, settings.redis_key)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            async with lab_session(settings):
                yield
        finally:
            if triage_client is None:
                client.close()
            if redis_client is None:
                store.close()

    app = FastAPI(title="tutorial-cases", lifespan=lifespan)
    metrics = configure_app(app, settings)
    outcomes = Counter(
        "ccm_cases_completed_total", "Persisted processing outcomes observed by this process.",
        ["outcome"], registry=metrics.registry,
    )
    for outcome in ("resolved", "routed", "failed"):
        outcomes.labels(outcome)  # Expose zero before the first case.

    @app.exception_handler(RedisError)
    async def unavailable(request: Request, exc: RedisError) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": "Case storage is unavailable"})

    @app.get("/health/ready", include_in_schema=False)
    def ready() -> dict[str, str]:
        # Reads/writes depend on Redis; listing cases does not depend on triage.
        check_probe(settings, "unready")
        store.ping()
        return {"status": "ready"}

    @app.get("/cases", response_model=list[Case])
    def list_cases() -> list[Case]:
        return repo.list()

    @app.get("/cases/{case_id}", response_model=Case)
    def get_case(case_id: str, request: Request) -> Case:
        request.state.case_id = case_id
        case = repo.get(case_id)
        if case is None:
            raise HTTPException(status_code=404, detail="Case not found")
        return case

    @app.post("/cases", response_model=Case, status_code=201)
    def create_case(payload: CaseCreate, request: Request) -> Case:
        event = IntakeEvent(**payload.model_dump())
        case = Case.from_intake(event)
        request.state.case_id = case.case_id
        case.status = CaseStatus.TRIAGING
        case.log("Saved before synchronous triage; no durable workflow")
        repo.save(case)

        try:
            response = client.post(
                "/triage", json=event.model_dump(mode="json"),
                headers={"X-Request-ID": request.state.request_id},
            )
            response.raise_for_status()
            result = TriageResult.model_validate_json(response.content)
        except (httpx.HTTPError, ValidationError) as exc:
            case.status = CaseStatus.FAILED
            case.log("Triage failed or timed out; no automatic retry")
            repo.save(case)
            outcomes.labels("failed").inc()
            raise HTTPException(status_code=502, detail={
                "case_id": case.case_id,
                "message": "Triage unavailable; case saved as failed",
            }) from exc

        case.triage = result
        case.assigned_team = result.suggested_team
        case.status = (
            CaseStatus.ROUTED
            if result.requires_human or result.priority == CasePriority.URGENT
            else CaseStatus.RESOLVED
        )
        case.log(f"Triaged and routed to {case.assigned_team}; status={case.status}")
        repo.save(case)
        outcomes.labels(case.status.value).inc()
        return case

    return app
