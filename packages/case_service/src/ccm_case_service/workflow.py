"""Dapr Workflow definition for the case lifecycle.

The workflow orchestrates the end-to-end handling of a case:

    intake -> persist -> triage (agent/LLM) -> route -> finalize

Each step is a Dapr *activity*. Activities are the only place that perform
side effects (state writes, service invocation, pub/sub), which keeps the
workflow function deterministic and replay-safe as Dapr requires.
"""

from __future__ import annotations

from datetime import timedelta

from ccm_common import constants
from ccm_common.dapr_client import CaseRepository, invoke, publish
from ccm_common.logging import get_logger
from ccm_common.models import (
    Case,
    CasePriority,
    CaseStatus,
    IntakeEvent,
    TriageResult,
)
from dapr.ext.workflow import (
    DaprWorkflowContext,
    RetryPolicy,
    WorkflowActivityContext,
    WorkflowRuntime,
)

logger = get_logger("ccm.case.workflow")

wfr = WorkflowRuntime()
_repo = CaseRepository()

# Retry the (network-bound) triage activity a few times with backoff.
_triage_retry = RetryPolicy(
    first_retry_interval=timedelta(seconds=2),
    max_number_of_attempts=4,
    backoff_coefficient=2.0,
    max_retry_interval=timedelta(seconds=30),
)


@wfr.workflow(name="case_lifecycle")
def case_lifecycle(ctx: DaprWorkflowContext, wf_input: dict):
    """Top-level orchestration for a single case."""
    case_id: str = wf_input["case_id"]

    if not ctx.is_replaying:
        logger.info("Starting workflow for case %s", case_id)

    yield ctx.call_activity(persist_case, input=wf_input)

    triage: dict = yield ctx.call_activity(
        triage_case, input=wf_input, retry_policy=_triage_retry
    )

    yield ctx.call_activity(
        apply_triage, input={"case_id": case_id, "triage": triage}
    )

    yield ctx.call_activity(route_case, input={"case_id": case_id})

    final_status: str = yield ctx.call_activity(finalize_case, input={"case_id": case_id})

    return {"case_id": case_id, "status": final_status}


# --------------------------------------------------------------------------
# Activities
# --------------------------------------------------------------------------


@wfr.activity(name="persist_case")
def persist_case(ctx: WorkflowActivityContext, wf_input: dict) -> str:
    event = IntakeEvent.model_validate(wf_input)
    case = Case.from_intake(event)
    case.workflow_instance_id = ctx.workflow_id
    case.status = CaseStatus.TRIAGING
    case.log("Workflow started; awaiting triage")
    _repo.save(case)
    return case.case_id


@wfr.activity(name="triage_case")
def triage_case(ctx: WorkflowActivityContext, wf_input: dict) -> dict:
    event = IntakeEvent.model_validate(wf_input)
    raw = invoke(app_id=constants.APPID_AGENT, method="triage", data=event)
    result = TriageResult.model_validate_json(raw)
    return result.model_dump(mode="json")


@wfr.activity(name="apply_triage")
def apply_triage(ctx: WorkflowActivityContext, payload: dict) -> str:
    case = _require_case(payload["case_id"])
    triage = TriageResult.model_validate(payload["triage"])
    case.triage = triage
    case.status = CaseStatus.TRIAGED
    case.log(
        f"Triaged: category={triage.category}, priority={triage.priority}, "
        f"team={triage.suggested_team}"
    )
    _repo.save(case)
    return case.case_id


@wfr.activity(name="route_case")
def route_case(ctx: WorkflowActivityContext, payload: dict) -> str:
    case = _require_case(payload["case_id"])
    team = case.triage.suggested_team if case.triage else "operations"
    case.assigned_team = team
    case.status = CaseStatus.ROUTED
    case.log(f"Routed to team '{team}'")
    _repo.save(case)
    _publish_updated(case)
    return team


@wfr.activity(name="finalize_case")
def finalize_case(ctx: WorkflowActivityContext, payload: dict) -> str:
    case = _require_case(payload["case_id"])
    requires_human = bool(case.triage and case.triage.requires_human)
    is_urgent = bool(case.triage and case.triage.priority == CasePriority.URGENT)

    if requires_human or is_urgent:
        # Leave the case routed for a human handler to pick up.
        case.log("Held for human handling")
    else:
        case.status = CaseStatus.RESOLVED
        case.log("Auto-resolved by agent")
    _repo.save(case)
    _publish_updated(case)
    return case.status.value


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def _require_case(case_id: str) -> Case:
    case = _repo.get(case_id)
    if case is None:
        raise RuntimeError(f"case {case_id} not found in state store")
    return case


def _publish_updated(case: Case) -> None:
    publish(constants.TOPIC_UPDATED, case)
