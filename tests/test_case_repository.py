from __future__ import annotations

import json
from dataclasses import dataclass

from ccm_common import constants
from ccm_common.dapr_client import CaseRepository
from ccm_common.settings import Settings
from grpc import RpcError, StatusCode


class FakeRpcError(RpcError):
    def __init__(self, code: StatusCode, details: str) -> None:
        self._code = code
        self._details = details

    def code(self) -> StatusCode:
        return self._code

    def details(self) -> str:
        return self._details


@dataclass
class StateItem:
    data: bytes
    etag: str


class ConcurrentIndexClient:
    def __init__(self) -> None:
        self.index = ["existing"]
        self.etag = 1
        self.save_attempts = 0

    def get_state(self, *, store_name: str, key: str) -> StateItem:
        assert store_name == constants.STATESTORE_NAME
        assert key == constants.CASE_INDEX_KEY
        return StateItem(json.dumps(self.index).encode(), str(self.etag))

    def save_state(self, *, value: str, etag: str, **kwargs) -> None:
        self.save_attempts += 1
        if self.save_attempts == 1:
            # Another writer wins between our first read and write.
            self.index.append("concurrent")
            self.etag += 1
            raise FakeRpcError(StatusCode.ABORTED, "etag mismatch")
        assert etag == str(self.etag)
        self.index = json.loads(value)
        self.etag += 1


def test_case_index_retries_without_losing_concurrent_writer() -> None:
    client = ConcurrentIndexClient()
    repository = CaseRepository(settings=Settings())

    repository._add_to_index(client, "new-case")

    assert client.save_attempts == 2
    assert client.index == ["existing", "concurrent", "new-case"]


def test_case_index_does_not_write_existing_case() -> None:
    client = ConcurrentIndexClient()
    repository = CaseRepository(settings=Settings())

    repository._add_to_index(client, "existing")

    assert client.save_attempts == 0
