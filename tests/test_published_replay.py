import json

from agent.investigator import RunResult
from evals.publish import publish
from ui import results as R


def _make_run(tmp_path, ids=("bad_deploy-0", "bad_deploy-1")):
    d = tmp_path / "reports" / "r1"
    (d / "traces").mkdir(parents=True)
    for i in ids[:1]:  # the second incident has a row but no trace file
        RunResult(i, None, 0, "no_report", trace=[]).save(d / "traces" / f"{i}.json")
    (d / "traces" / "half_written.json").write_text("{")  # not in the summary rows, so never copied
    rows = [{"id": i, "stop_reason": "report", "steps": 1} for i in ids]
    (d / "summary.json").write_text(json.dumps({"split": "dev", "summary": {
        "n": len(rows), "root_cause_correct": 0, "evidence_cited": 0, "wrong_blame": 0,
        "no_report": 0, "avg_steps": 1.0}, "runs": rows}))


def test_publish_copies_only_traces_of_finished_incidents(tmp_path):
    _make_run(tmp_path)
    publish("r1", "m", tmp_path / "reports", tmp_path / "results")
    assert R.published_traces(tmp_path / "results") == {"r1": ["bad_deploy-0"]}
    assert R.load_trace("r1", "bad_deploy-0", tmp_path / "results")["scenario_id"] == "bad_deploy-0"
    assert R.load_trace("r1", "nope", tmp_path / "results") is None


def test_replay_helpers_survive_missing_data(tmp_path):
    assert R.published_traces(tmp_path / "none") == {}
    assert R.incident_alert("nope", tmp_path) == ""
    assert R.verdict({"scenario_id": "x"}, "nope", tmp_path) is None


def test_verdict_scores_with_the_run_scoring_code():
    answer = json.loads((R.SCENARIOS / "bad_deploy-0" / "answer.json").read_text())
    good = {"root_cause_category": answer["root_cause_category"], "component": answer["component"],
            "confidence": "high", "summary": "s", "evidence": [],
            "action_type": answer["correct_action"]["type"],
            "action_target": answer["correct_action"]["target"]}
    trace = RunResult("bad_deploy-0", good, 1, "report").__dict__
    v = R.verdict(trace, "bad_deploy-0")
    assert v["root_cause_correct"] is True and v["true_cause"] == answer["root_cause_category"]
    wrong = RunResult("bad_deploy-0", {**good, "root_cause_category": "memory_leak"}, 1, "report").__dict__
    assert R.verdict(wrong, "bad_deploy-0")["root_cause_correct"] is False
