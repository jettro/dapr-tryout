"""Shared in-memory Redis protocol double; no Redis server is started."""

from unittest.mock import Mock

import pytest
from redis import Redis


@pytest.fixture
def store():
    data = {}
    client = Mock(spec=Redis)
    client.hset.side_effect = lambda key, field, value: data.__setitem__((key, field), value)
    client.hget.side_effect = lambda key, field: data.get((key, field))
    client.hvals.side_effect = lambda key: [v for (k, _), v in data.items() if k == key]
    return client
