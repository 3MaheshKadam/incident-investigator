import json

import pytest

from evals.publish import publish
from ui import results as R


def _summary(tmp_path, name, n=2):
    d = tmp_path / "reports" / name
    d.mkdir(parents=True)
    rows = [{"id": f"x-{i}", "stop_reason": "report", "steps": 4} for i in range(n)]
    (d / "summary.json").write_text(json.dumps({
        "split": "heldout",
        "summary": {"n": n, "root_cause_correct": n, "evidence_cited": n, "wrong_blame": 0, "no_report": 0,
                    "avg_steps": 4.0, "input_tokens": 1, "output_tokens": 1, "action_correct": n},
        "runs": rows}))


def test_publish_copies_summary_and_records_model(tmp_path):
    _summary(tmp_path, "heldout-plain")
    target = publish("heldout-plain", "gpt-oss-120b", tmp_path / "reports", tmp_path / "results", "plain")
    data = json.loads(target.read_text())
    assert data["model"] == "gpt-oss-120b" and data["split"] == "heldout" and len(data["runs"]) == 2
    rows = R.model_runs(tmp_path / "results")
    assert rows[0]["run"] == "heldout-plain" and rows[0]["root_cause_correct"] == 2 and rows[0]["note"] == "plain"


def test_publish_refuses_missing_or_empty_runs(tmp_path):
    with pytest.raises(FileNotFoundError):
        publish("nope", "m", tmp_path / "reports", tmp_path / "results")
    _summary(tmp_path, "empty", n=0)
    with pytest.raises(ValueError):
        publish("empty", "m", tmp_path / "reports", tmp_path / "results")
