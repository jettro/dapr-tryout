"""Thin helpers around the Dapr SDK used by the services.

Centralising these calls keeps the individual services small and makes the
Dapr building blocks that are in use obvious:

* pub/sub        -> ``publish``
* state store    -> ``CaseRepository``
* service invoke -> ``invoke``
* secret store   -> ``get_secret``
"""

from __future__ import annotations

import json
from collections.abc import Iterable

from dapr.clients import DaprClient

from ccm_common import constants
from ccm_common.logging import get_logger
from ccm_common.models import Case
from ccm_common.settings import Settings, get_settings

logger = get_logger("ccm.dapr")


def publish(topic: str, data: BaseLikeModel, settings: Settings | None = None) -> None:
    """Publish a Pydantic model to a pub/sub topic."""
    settings = settings or get_settings()
    with DaprClient() as client:
        client.publish_event(
            pubsub_name=settings.pubsub_name,
            topic_name=topic,
            data=data.model_dump_json(),
            data_content_type="application/json",
        )
    logger.info("Published to %s", topic)


def invoke(app_id: str, method: str, data: BaseLikeModel, http_verb: str = "POST") -> bytes:
    """Invoke a method on another Dapr app via service invocation."""
    with DaprClient() as client:
        resp = client.invoke_method(
            app_id=app_id,
            method_name=method,
            data=data.model_dump_json(),
            content_type="application/json",
            http_verb=http_verb,
        )
        return resp.data


def get_secret(secret_name: str, key: str, settings: Settings | None = None) -> str | None:
    """Read a single secret value from the Dapr secret store."""
    settings = settings or get_settings()
    try:
        with DaprClient() as client:
            resp = client.get_secret(store_name=settings.secretstore_name, key=secret_name)
        return resp.secret.get(key)
    except Exception as exc:  # noqa: BLE001 - secret store is optional in local dev
        logger.warning("Could not read secret %s/%s: %s", secret_name, key, exc)
        return None


class CaseRepository:
    """Persist and query :class:`Case` aggregates via the Dapr state store.

    A simple index (a JSON list of case ids) is maintained under a well-known
    key so the query API can list cases without relying on a store-specific
    query API.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.store = self.settings.statestore_name

    def save(self, case: Case) -> None:
        with DaprClient() as client:
            client.save_state(
                store_name=self.store,
                key=constants.case_state_key(case.case_id),
                value=case.model_dump_json(),
            )
            self._add_to_index(client, case.case_id)
        logger.info("Saved case %s (status=%s)", case.case_id, case.status)

    def get(self, case_id: str) -> Case | None:
        with DaprClient() as client:
            item = client.get_state(
                store_name=self.store, key=constants.case_state_key(case_id)
            )
        if not item.data:
            return None
        return Case.model_validate_json(item.data)

    def list(self) -> list[Case]:
        ids = self._read_index()
        if not ids:
            return []
        keys = [constants.case_state_key(cid) for cid in ids]
        with DaprClient() as client:
            resp = client.get_bulk_state(store_name=self.store, keys=keys)
        cases: list[Case] = []
        for item in resp.items:
            if item.data:
                cases.append(Case.model_validate_json(item.data))
        cases.sort(key=lambda c: c.received_at, reverse=True)
        return cases

    # -- index helpers -------------------------------------------------

    def _read_index(self) -> list[str]:
        with DaprClient() as client:
            item = client.get_state(store_name=self.store, key=constants.CASE_INDEX_KEY)
        if not item.data:
            return []
        try:
            return list(json.loads(item.data))
        except json.JSONDecodeError:
            return []

    def _add_to_index(self, client: DaprClient, case_id: str) -> None:
        item = client.get_state(store_name=self.store, key=constants.CASE_INDEX_KEY)
        ids: list[str] = []
        if item.data:
            try:
                ids = list(json.loads(item.data))
            except json.JSONDecodeError:
                ids = []
        if case_id not in ids:
            ids.append(case_id)
            client.save_state(
                store_name=self.store,
                key=constants.CASE_INDEX_KEY,
                value=json.dumps(ids),
            )


# Structural typing: anything with model_dump_json (i.e. a Pydantic model).
class BaseLikeModel:  # pragma: no cover - typing helper only
    def model_dump_json(self) -> str: ...


def as_json_list(cases: Iterable[Case]) -> str:
    return json.dumps([json.loads(c.model_dump_json()) for c in cases])
