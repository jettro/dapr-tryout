"""Fault contracts in-process; actual kubelet decisions need the cluster lab."""

import os
import subprocess
import sys

import httpx
from ccm_kubernetes import lab
from ccm_kubernetes.cases import create_app as cases_app
from ccm_kubernetes.settings import Settings
from ccm_kubernetes.triage import create_app as triage_app
from fastapi.testclient import TestClient


def test_readiness_and_liveness_faults_are_independent_and_reversible(tmp_path, monkeypatch):
    monkeypatch.setattr(lab, "LAB_DIRECTORY", tmp_path)
    with TestClient(triage_app(Settings(enable_lab_controls=True))) as client:
        (tmp_path / "unready").touch()
        assert client.get("/health/ready").status_code == 503
        assert client.get("/healthz").status_code == 200
        assert client.get("/metrics").status_code == 200
        assert client.post("/triage", json={"subject": "Invoice"}).status_code == 200
        assert client.get("/healthz").headers["connection"] == "close"
        (tmp_path / "unready").unlink()
        (tmp_path / "unhealthy").touch()
        assert client.get("/healthz").status_code == 503
        assert client.get("/health/ready").status_code == 200
        (tmp_path / "unhealthy").unlink()
        assert client.get("/healthz").status_code == 200


def test_disabled_lab_ignores_markers_and_does_not_clear_them(tmp_path, monkeypatch):
    monkeypatch.setattr(lab, "LAB_DIRECTORY", tmp_path)
    for name in ("unready", "unhealthy", "crash"):
        (tmp_path / name).touch()
    with TestClient(triage_app()) as client:
        assert client.get("/health/ready").status_code == 200
        assert client.get("/healthz").status_code == 200
    assert len(list(tmp_path.iterdir())) == 3


def test_new_process_session_clears_previous_faults(tmp_path, monkeypatch):
    monkeypatch.setattr(lab, "LAB_DIRECTORY", tmp_path)
    for name in ("unready", "unhealthy", "crash"):
        (tmp_path / name).touch()
    with TestClient(triage_app(Settings(enable_lab_controls=True))) as client:
        assert client.get("/healthz").status_code == 200
        assert not list(tmp_path.iterdir())


def test_crash_watcher_exits_a_child_process_without_shutdown(tmp_path):
    (tmp_path / "crash").touch()
    code = """
import asyncio
import sys
from pathlib import Path
from ccm_kubernetes import lab
lab.LAB_DIRECTORY = Path(sys.argv[1])
try:
    asyncio.run(lab.watch_crash())
finally:
    (lab.LAB_DIRECTORY / 'shutdown-ran').touch()
"""
    # Give the child the same package paths used by pytest, including offline deps.
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(map(str, sys.path))}
    result = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path)], env=env,
        capture_output=True, timeout=5,
    )
    assert result.returncode == 1, result.stderr
    assert b"Controlled lab crash" in result.stderr
    assert not (tmp_path / "shutdown-ran").exists()


def test_interrupted_handler_leaves_triaging_record_without_automatic_recovery(store):
    def interrupt(request):
        raise RuntimeError("Simulated interruption before the final state write")

    with httpx.Client(
        transport=httpx.MockTransport(interrupt), base_url="http://triage",
    ) as upstream:
        app = cases_app(redis_client=store, triage_client=upstream)
        with TestClient(app, raise_server_exceptions=False) as client:
            assert client.post("/cases", json={"subject": "Interrupted"}).status_code == 500
            case = client.get("/cases").json()[0]
            assert case["status"] == "triaging"
            assert app.state.metrics.registry.get_sample_value(
                "ccm_cases_completed_total", {"outcome": "failed"},
            ) == 0
        with TestClient(cases_app(redis_client=store, triage_client=upstream)) as restarted:
            assert restarted.get(f'/cases/{case["case_id"]}').json()["status"] == "triaging"
