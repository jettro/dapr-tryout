"""Exercise bounded lab controls without CPU saturation, cgroups or real OOM."""

import pytest
from ccm_kubernetes.pressure import resident_memory
from ccm_kubernetes.settings import Settings
from ccm_kubernetes.triage import create_app
from fastapi.testclient import TestClient


def test_small_enabled_workloads_keep_the_business_contract_and_close_connections():
    settings = Settings(triage_cpu_iterations=1, triage_memory_mib=1, close_connections=True)
    app = create_app(settings)
    with TestClient(app) as client:
        assert len(app.state.lab_memory) == 1024 * 1024
        response = client.post("/triage", json={"subject": "Invoice question"})
        assert response.status_code == 200
        assert response.json()["suggested_team"] == "billing"
        assert response.headers["connection"] == "close"
        assert client.get("/health/ready").status_code == 200
    assert not hasattr(app.state, "lab_memory")


def test_memory_work_touches_pages_and_controls_have_limits():
    block = resident_memory(1)
    assert block[0] == block[-4096] == 1 and block[1] == 0
    assert resident_memory(0) == bytearray()
    for field, value in [
        ("triage_memory_mib", -1), ("triage_memory_mib", 257),
        ("triage_cpu_iterations", -1), ("triage_cpu_iterations", 1000001),
    ]:
        with pytest.raises(ValueError):
            Settings(**{field: value})
