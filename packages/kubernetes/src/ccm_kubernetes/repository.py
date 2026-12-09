"""Direct Redis storage without a Dapr state API or a separate case ID index."""

from ccm_common.models import Case
from redis import Redis


class CaseRepository:
    def __init__(self, client: Redis, key: str):
        self.client = client
        self.key = key

    def save(self, case: Case) -> None:
        # Each case is its own hash field. Independent inserts do not race on
        # a read/modify/write JSON index. Concurrent edits to ONE case are not supported.
        self.client.hset(self.key, case.case_id, case.model_dump_json())

    def get(self, case_id: str) -> Case | None:
        value = self.client.hget(self.key, case_id)
        return Case.model_validate_json(value) if value else None

    def list(self) -> list[Case]:
        # Intentionally bounded to a teaching workload; no paginated query model.
        cases = [Case.model_validate_json(v) for v in self.client.hvals(self.key)]
        return sorted(cases, key=lambda case: case.received_at, reverse=True)
