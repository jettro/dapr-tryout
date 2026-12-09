"""Deterministic triage with controllable latency/failure, without an LLM or Dapr."""

import asyncio
import time
from contextlib import asynccontextmanager

from ccm_common.models import CasePriority, IntakeEvent, TriageResult
from fastapi import FastAPI, HTTPException, Request

from ccm_kubernetes.lab import check_probe, lab_session
from ccm_kubernetes.pressure import cpu_work, resident_memory
from ccm_kubernetes.settings import Settings
from ccm_kubernetes.web import configure_app


def classify(event: IntakeEvent) -> TriageResult:
    text = f"{event.subject} {event.body}".lower()
    billing = any(word in text for word in ("invoice", "refund", "payment"))
    team = "billing" if billing else "technical"
    urgent = "urgent" in text
    human = urgent or "refund" in text
    return TriageResult(
        category=team,
        priority=CasePriority.URGENT if urgent else CasePriority.MEDIUM,
        summary=f"Review requested: {event.subject}",
        suggested_team=team,
        suggested_reply=f"We have received your request: {event.subject}.",
        requires_human=human,
        tags=["deterministic-tutorial"],
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Uvicorn waits for lifespan startup before serving requests.
        async with lab_session(settings):
            await asyncio.sleep(settings.startup_delay_seconds)
            app.state.lab_memory = resident_memory(settings.triage_memory_mib)
            try:
                yield
            finally:
                del app.state.lab_memory

    app = FastAPI(title="tutorial-triage", lifespan=lifespan)
    configure_app(app, settings)

    @app.get("/health/ready", include_in_schema=False)
    def ready() -> dict[str, str]:
        check_probe(settings, "unready")
        return {"status": "ready"}

    @app.post("/triage", response_model=TriageResult)
    def triage(event: IntakeEvent, request: Request) -> TriageResult:
        request.state.case_id = event.case_id
        time.sleep(settings.triage_delay_seconds)
        cpu_work(settings.triage_cpu_iterations)
        if settings.triage_fail:
            raise HTTPException(status_code=503, detail="Controlled tutorial triage failure")
        return classify(event)

    return app
