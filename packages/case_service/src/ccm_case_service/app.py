"""Case service FastAPI app.

Responsibilities:
* Subscribe to the intake topic (pub/sub) and start a Dapr Workflow per case.
* Host the Dapr Workflow runtime (workflow + activities).
* Expose a query API used by the frontend (list/get cases, workflow status).
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Protocol

from ccm_common import constants
from ccm_common.dapr_client import CaseRepository
from ccm_common.logging import get_logger
from ccm_common.models import Case, IntakeEvent
from ccm_common.settings import get_settings
from ccm_common.web import add_health_routes
from dapr.ext.fastapi import DaprApp
from dapr.ext.workflow import DaprWorkflowClient
from fastapi import FastAPI, HTTPException
from grpc import RpcError, StatusCode
from pydantic import BaseModel, ConfigDict

from ccm_case_service.workflow import case_lifecycle, wfr

logger = get_logger("ccm.case.app")
settings = get_settings()
repo = CaseRepository()


class IntakeCloudEvent(BaseModel):
    """CloudEvent envelope delivered by Dapr pub/sub; we only need ``data``."""

    model_config = ConfigDict(extra="ignore")
    data: IntakeEvent


class WorkflowScheduler(Protocol):
    def schedule_new_workflow(self, workflow, *, input: dict, instance_id: str) -> str: ...


@asynccontextmanager
async def lifespan(_: FastAPI):
    logger.info("Starting Dapr Workflow runtime")
    wfr.start()
    try:
        yield
    finally:
        logger.info("Shutting down Dapr Workflow runtime")
        wfr.shutdown()


app = FastAPI(title="Case Management - Case Service", lifespan=lifespan)
dapr_app = DaprApp(app)
add_health_routes(app)


@dapr_app.subscribe(
    pubsub=settings.pubsub_name,
    topic=constants.TOPIC_INTAKE,
    dead_letter_topic=constants.TOPIC_INTAKE_DEADLETTER,
)
def on_intake(event: IntakeCloudEvent) -> dict[str, str]:
    return handle_intake(event, repo, DaprWorkflowClient())


def handle_intake(
    event: IntakeCloudEvent,
    repository: CaseRepository,
    workflow_client: WorkflowScheduler,
) -> dict[str, str]:
    """Start a case lifecycle workflow for each intake event."""
    intake = event.data

    # The case record is the durable inbox marker after the first workflow
    # activity. It prevents a redelivered message from reusing a completed
    # workflow instance id.
    if repository.get(intake.case_id) is not None:
        logger.info("Ignoring already-persisted intake for case %s", intake.case_id)
        return {"status": "SUCCESS"}

    try:
        workflow_client.schedule_new_workflow(
            workflow=case_lifecycle,
            input=intake.model_dump(mode="json"),
            instance_id=intake.case_id,
        )
        logger.info("Scheduled workflow for case %s", intake.case_id)
    except RpcError as exc:
        if exc.code() == StatusCode.ALREADY_EXISTS:
            logger.info("Workflow already active for case %s", intake.case_id)
            return {"status": "SUCCESS"}
        # Let FastAPI return an error. The Dapr inbound resiliency policy then
        # redelivers the message and eventually routes it to the dead-letter
        # topic instead of silently acknowledging a transient failure.
        logger.exception("Could not schedule workflow for %s", intake.case_id)
        raise
    return {"status": "SUCCESS"}


@app.get("/cases", response_model=list[Case])
def list_cases() -> list[Case]:
    return repo.list()


@app.get("/cases/{case_id}", response_model=Case)
def get_case(case_id: str) -> Case:
    case = repo.get(case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="case not found")
    return case


@app.get("/cases/{case_id}/workflow")
def get_workflow(case_id: str) -> dict[str, str | None]:
    """Return the Dapr Workflow runtime status for a case."""
    client = DaprWorkflowClient()
    try:
        state = client.get_workflow_state(case_id)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if state is None:
        raise HTTPException(status_code=404, detail="no workflow for case")
    return {
        "instance_id": case_id,
        "runtime_status": str(state.runtime_status),
    }
