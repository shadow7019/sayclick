import json
import stat
from sayclick.clock import SessionClock
from sayclick.telemetry import Telemetry, export_dataset, label_outcome


def test_label_outcome():
    assert label_outcome("done") == "success"
    assert label_outcome("error") == "failure"
    assert label_outcome("timeout") == "failure"
    assert label_outcome("stopped") == "stopped"
    assert label_outcome("asked") == "needs_input"
    assert label_outcome("whatever") == "unknown"
    assert label_outcome(None) == "unknown"


def test_outcome_event_and_export(tmp_path):
    t = Telemetry(tmp_path / "runs", SessionClock(), session_id="s1")
    t.event("task_start", task_id=1, mode="drive")
    t.outcome("done", task_id=1, summary="sent", turns=3, commands=5)
    t.event("run_done", status="error", summary="boom", turns=1, commands=0)
    t.close()
    recs = export_dataset(tmp_path / "runs")
    assert [(r["label"], r["status"]) for r in recs] == [("success", "done"), ("failure", "error")]
    out = tmp_path / "data.jsonl"
    export_dataset(tmp_path / "runs", out)
    lines = [json.loads(x) for x in out.read_text().splitlines()]
    assert len(lines) == 2 and lines[0]["task_id"] == 1
    assert stat.S_IMODE(out.stat().st_mode) == 0o600


def test_export_empty(tmp_path):
    assert export_dataset(tmp_path / "nope") == []
