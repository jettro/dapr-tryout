"""Agent FastAPI app: exposes a /triage endpoint invoked via Dapr."""

from __future__ import annotations

from ccm_common.logging import get_logger
from ccm_common.models import IntakeEvent, TriageResult
from ccm_common.web import add_health_routes
from fastapi import FastAPI, HTTPException

from ccm_agent.triage import TriageAgent

logger = get_logger("ccm.agent.app")

app = FastAPI(title="Case Management - Agent")
add_health_routes(app)

_agent = TriageAgent()


@app.post("/triage", response_model=TriageResult)
def triage(event: IntakeEvent) -> TriageResult:
    """Triage a single case. Invoked by the case-service workflow via Dapr."""
    try:
        result = _agent.triage(event)
    except Exception as exc:  # noqa: BLE001 - surface a clean 502 to the caller
        logger.exception("Triage failed for case %s", event.case_id)
        raise HTTPException(status_code=502, detail=f"triage failed: {exc}") from exc
    logger.info(
        "Case %s triaged: priority=%s team=%s",
        event.case_id,
        result.priority,
        result.suggested_team,
    )
    return result
