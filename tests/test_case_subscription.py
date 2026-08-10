from __future__ import annotations

import pytest
from ccm_case_service.app import IntakeCloudEvent, dapr_app, handle_intake
from ccm_common.models import Case, IntakeEvent
from grpc import RpcError, StatusCode


class FakeRpcError(RpcError):
    def __init__(self, code: StatusCode, details: str) -> None:
        self._code = code
        self._details = details

    def code(self) -> StatusCode:
        return self._code

    def details(self) -> str:
        return self._details


class FakeRepository:
    def __init__(self, case: Case | None = None) -> None:
        self.case = case

    def get(self, case_id: str) -> Case | None:
        return self.case


class FakeWorkflowClient:
    def __init__(self, error: RpcError | None = None) -> None:
        self.error = error
        self.calls: list[dict] = []

    def schedule_new_workflow(self, workflow, *, input: dict, instance_id: str) -> str:
        self.calls.append({"workflow": workflow, "input": input, "instance_id": instance_id})
        if self.error:
            raise self.error
        return instance_id


def _event() -> IntakeCloudEvent:
    return IntakeCloudEvent(data=IntakeEvent(case_id="case-1", subject="Help"))


def test_intake_subscription_has_a_dead_letter_topic() -> None:
    subscription = next(
        item for item in dapr_app._subscriptions if item["topic"] == "case.intake"
    )

    assert subscription["deadLetterTopic"] == "case.intake.deadletter"


def test_persisted_case_is_acknowledged_without_starting_workflow() -> None:
    client = FakeWorkflowClient()
    result = handle_intake(
        _event(),
        FakeRepository(Case(case_id="case-1", subject="Help")),
        client,
    )

    assert result == {"status": "SUCCESS"}
    assert client.calls == []


def test_active_duplicate_workflow_is_acknowledged() -> None:
    client = FakeWorkflowClient(
        FakeRpcError(StatusCode.ALREADY_EXISTS, "workflow already exists")
    )

    result = handle_intake(_event(), FakeRepository(), client)

    assert result == {"status": "SUCCESS"}


def test_transient_workflow_failure_is_propagated_for_redelivery() -> None:
    error = FakeRpcError(StatusCode.UNAVAILABLE, "workflow backend unavailable")
    client = FakeWorkflowClient(error)

    with pytest.raises(RpcError) as raised:
        handle_intake(_event(), FakeRepository(), client)

    assert raised.value is error
