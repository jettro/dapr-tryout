"""Client wrappers that call the backend services via Dapr service invocation.

The frontend never talks to the state store or pub/sub directly; it invokes the
``intake-api`` (to create cases) and the ``case-service`` (to read them) by
their Dapr app-ids. This showcases Dapr service invocation (mTLS, retries,
name resolution) between pods.
"""

from __future__ import annotations

import json

from ccm_common.logging import get_logger
from ccm_common.models import Case, CaseCreate
from ccm_common.settings import get_settings
from dapr.clients import DaprClient

logger = get_logger("ccm.frontend.client")
settings = get_settings()


def create_case(payload: CaseCreate) -> dict:
    with DaprClient() as client:
        resp = client.invoke_method(
            app_id=settings.intake_api_app_id,
            method_name="cases",
            data=payload.model_dump_json(),
            content_type="application/json",
            http_verb="POST",
        )
    return json.loads(resp.data or b"{}")


def list_cases() -> list[Case]:
    with DaprClient() as client:
        resp = client.invoke_method(
            app_id=settings.case_service_app_id,
            method_name="cases",
            data=b"",
            http_verb="GET",
        )
    data = json.loads(resp.data or b"[]")
    return [Case.model_validate(item) for item in data]


def get_case(case_id: str) -> Case | None:
    with DaprClient() as client:
        resp = client.invoke_method(
            app_id=settings.case_service_app_id,
            method_name=f"cases/{case_id}",
            data=b"",
            http_verb="GET",
        )
    if not resp.data:
        return None
    return Case.model_validate_json(resp.data)
