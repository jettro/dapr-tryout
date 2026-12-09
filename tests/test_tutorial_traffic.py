"""Check the driver's request/error contract without issuing network traffic."""

import importlib.util
import io
import json
import sys
from pathlib import Path
from threading import Barrier, Lock
from urllib.error import HTTPError, URLError

import pytest


def test_concurrent_driver_bounds_requests_and_reports_summary(driver, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", [
        "traffic", "--requests", "6", "--concurrency", "3", "--interval", "0",
    ])
    barrier = Barrier(3)
    lock = Lock()
    received = []

    def send(base, subject, request_id, timeout):
        with lock:
            received.append(request_id)
        barrier.wait(timeout=2)
        return {"http_status": 201, "round_trip_ms": 10, "request_id": request_id}

    monkeypatch.setattr(driver, "send_case", send)
    assert driver.main() == 0
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert len(set(received)) == 6 and len(rows) == 7
    assert rows[-1]["summary"] == {"201": 6}
    assert rows[-1]["completed"] == 6 and rows[-1]["p95_ms"] == 10


def test_duration_stops_new_requests_and_finishes_inflight_work(driver, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["traffic", "--duration", "1", "--interval", "0"])
    clock = {"now": 0}
    monkeypatch.setattr(driver.time, "monotonic", lambda: clock["now"])
    monkeypatch.setattr(driver.time, "sleep", lambda seconds: None)

    def send(*args):
        clock["now"] = 2  # A response can arrive after the submission deadline.
        return {"http_status": 201, "round_trip_ms": 2000}

    monkeypatch.setattr(driver, "send_case", send)
    assert driver.main() == 0
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert rows[-1]["completed"] == 1 and rows[-1]["elapsed_seconds"] == 2


@pytest.fixture
def driver():
    script = Path(__file__).parents[1] / "scripts/tutorial-traffic.py"
    spec = importlib.util.spec_from_file_location("tutorial_traffic", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_driver_submits_one_correlated_case_and_reports_its_outcome(driver, monkeypatch):
    received = []

    class Response(io.BytesIO):
        status = 201

    def respond(request, timeout):
        received.append(request)
        assert timeout == 12
        return Response(b'{"case_id":"case-123","status":"resolved"}')

    monkeypatch.setattr(driver, "urlopen", respond)
    result = driver.send_case("http://cases:8000/", "Invoice question", "observe-001", 12)
    assert received[0].full_url == "http://cases:8000/cases"
    assert received[0].get_header("X-request-id") == "observe-001"
    assert json.loads(received[0].data)["subject"] == "Invoice question"
    assert result["http_status"] == 201 and result["case_id"] == "case-123"
    assert result["case_status"] == "resolved" and result["round_trip_ms"] >= 0


def test_driver_reports_failed_response_with_case_id_without_retry(driver, monkeypatch):
    calls = []

    def fail(request, timeout):
        calls.append(request)
        raise HTTPError(
            request.full_url, 502, "Bad gateway", {},
            io.BytesIO(b'{"detail":{"case_id":"failed-123","message":"triage failed"}}'),
        )

    monkeypatch.setattr(driver, "urlopen", fail)
    result = driver.send_case("http://cases:8000", "Example", "failed-001", 12)
    assert result["http_status"] == 502 and result["case_id"] == "failed-123"
    assert len(calls) == 1


def test_driver_distinguishes_network_failure_from_http_response(driver, monkeypatch):
    def fail(request, timeout):
        raise URLError("Connection refused")

    monkeypatch.setattr(driver, "urlopen", fail)
    result = driver.send_case("http://cases:8000", "Example", "offline-001", 12)
    assert result["http_status"] == "network_error"
    assert result["case_id"] is None
