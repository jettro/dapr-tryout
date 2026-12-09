"""Check the status gate used before interrupting work in the lab."""

import importlib.util
import io
import json
import sys
from pathlib import Path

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
