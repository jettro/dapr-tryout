"""Intake API: accepts cases over REST and publishes them to the intake topic.

This is a thin gateway. It does not talk to the state store directly; instead it
publishes an :class:`IntakeEvent` to Dapr pub/sub, decoupling intake from the
case-service that owns the workflow and state.
"""

from __future__ import annotations

from ccm_common import constants
from ccm_common.dapr_client import publish
from ccm_common.logging import get_logger
from ccm_common.models import CaseChannel, CaseCreate, IntakeEvent
from ccm_common.web import add_health_routes
from fastapi import FastAPI

logger = get_logger("ccm.api")

app = FastAPI(title="Case Management - Intake API")
add_health_routes(app)


@app.post("/cases", status_code=202)
def create_case(payload: CaseCreate) -> dict[str, str]:
    """Accept a new case and publish it to the intake topic."""
    event = IntakeEvent(
        subject=payload.subject,
        body=payload.body,
        channel=payload.channel or CaseChannel.API,
        reporter=payload.reporter,
        metadata=payload.metadata,
    )
    publish(constants.TOPIC_INTAKE, event)
    logger.info("Accepted case %s via %s", event.case_id, event.channel)
    return {"case_id": event.case_id, "status": "accepted"}
