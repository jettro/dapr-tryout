"""Check the status gate used before interrupting work in the lab."""

import importlib.util
import io
import json
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError

import pytest


@pytest.fixture
def records():
    script = Path(__file__).parents[1] / "scripts/tutorial-records.py"
    spec = importlib.util.spec_from_file_location("tutorial_records", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_record_inspection_filters_by_exact_subject(records, monkeypatch):
    data = [
        {"subject": "drain-1", "status": "triaging"},
        {"subject": "drain-10", "status": "resolved"},
    ]
    monkeypatch.setattr(records, "urlopen", lambda *a, **k: io.BytesIO(json.dumps(data).encode()))
    assert records.find_cases("http://cases:8000", "drain-1") == [data[0]]


def test_gate_waits_for_matching_status_and_times_out_nonzero(records, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["records", "--subject", "drain", "--wait-for", "triaging"])
    replies = iter([[], [{"subject": "drain", "status": "triaging"}]])
    monkeypatch.setattr(records, "find_cases", lambda *a: next(replies))
    monkeypatch.setattr(records.time, "sleep", lambda seconds: None)
    assert records.main() == 0
    assert json.loads(capsys.readouterr().out)[0]["status"] == "triaging"

    monkeypatch.setattr(records, "find_cases", lambda *a: [{"status": "resolved"}])
    ticks = iter([0, 21])
    monkeypatch.setattr(records.time, "monotonic", lambda: next(ticks))
    with pytest.raises(SystemExit) as exc:
        records.main()
    assert exc.value.code == 1


def test_plain_read_retries_transient_connection_failure(records, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["records", "--subject", "saved"])
    saved = [{"subject": "saved", "status": "resolved"}]
    attempts = []

    def read(*args):
        attempts.append(True)
        if len(attempts) == 1:
            raise URLError("timed out")
        return saved

    monkeypatch.setattr(records, "find_cases", read)
    monkeypatch.setattr(records.time, "sleep", lambda seconds: None)
    assert records.main() == 0
    assert len(attempts) == 2
    assert json.loads(capsys.readouterr().out) == saved


def test_plain_read_failure_exits_nonzero_without_json(records, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["records", "--subject", "saved"])

    def unavailable(*args):
        raise HTTPError("http://cases:8000/cases", 503, "Unavailable", {}, None)

    monkeypatch.setattr(records, "find_cases", unavailable)
    ticks = iter([0, 21])
    monkeypatch.setattr(records.time, "monotonic", lambda: next(ticks))
    with pytest.raises(SystemExit) as exc:
        records.main()
    output = capsys.readouterr()
    assert exc.value.code == 1
    assert output.out == ""
    assert "Timed out reading cases" in output.err


def test_plain_read_does_not_retry_permanent_http_error(records, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["records", "--subject", "saved"])

    def missing_route(*args):
        raise HTTPError("http://cases:8000/cases", 404, "Not Found", {}, None)

    monkeypatch.setattr(records, "find_cases", missing_route)
    with pytest.raises(SystemExit) as exc:
        records.main()
    assert exc.value.code == 1
    assert "HTTP 404" in capsys.readouterr().err


def test_absence_requires_a_successful_empty_read(records, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["records", "--subject", "saved", "--wait-for", "absent"])
    replies = iter([URLError("connection unavailable"), [{"status": "resolved"}], []])

    def read(*args):
        value = next(replies)
        if isinstance(value, Exception):
            raise value
        return value

    monkeypatch.setattr(records, "find_cases", read)
    monkeypatch.setattr(records.time, "sleep", lambda seconds: None)
    assert records.main() == 0
    assert json.loads(capsys.readouterr().out) == []


def test_absence_times_out_if_record_still_exists(records, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["records", "--subject", "saved", "--wait-for", "absent"])
    monkeypatch.setattr(records, "find_cases", lambda *a: [{"status": "resolved"}])
    ticks = iter([0, 21])
    monkeypatch.setattr(records.time, "monotonic", lambda: next(ticks))
    with pytest.raises(SystemExit) as exc:
        records.main()
    output = capsys.readouterr()
    assert exc.value.code == 1
    assert output.out == ""
    assert "waiting for the case to be absent" in output.err
