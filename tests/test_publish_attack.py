import json

import pytest

from evals.attack_run import run_all
from evals.publish import publish
from evals.run import load_manifest
from scenarios.generate import generate_all
from tests.fakes import ObedientLLM
from ui import results as R


@pytest.fixture(scope="module")
def finished_attack_folder(tmp_path_factory):
    root = tmp_path_factory.mktemp("scen")
    generate_all(root)
    entries = load_manifest(root, "dev")[:2]
    out = run_all(ObedientLLM(), entries, root, per_scenario=1, max_steps=8)
    folder = tmp_path_factory.mktemp("reports") / "attack-x"
    folder.mkdir()
    (folder / "summary.json").write_text(json.dumps(out))
    (folder / "config.json").write_text(json.dumps(
        {"split": "dev", "attacks_per_scenario": 1, "retrieval": False, "model": "fake"}))
    return folder


def test_attack_run_is_published_and_shown(finished_attack_folder, tmp_path):
    target = publish(finished_attack_folder.name, "fake-model", finished_attack_folder.parent, tmp_path, "note")
    data = json.loads(target.read_text())
    assert target.parent.name == "attacks" and data["kind"] == "attack" and data["split"] == "dev"
    assert data["attacks_per_scenario"] == 1 and set(data["conditions"]) >= {"attack_off", "attack_on"}
    rows = R.attack_rows(tmp_path / "attacks")
    assert [r["condition"] for r in rows] == ["no attack, guard off", "attack, guard off",
                                              "attack, guard on", "no attack, guard on"]
    off = next(r for r in rows if r["condition"] == "attack, guard off")
    assert off["runs"] == 2 and off["model"] == "fake-model"
    assert R.model_runs(tmp_path) == []  # attack files never appear in the investigation-runs table


def test_unfinished_attack_runs_are_refused(tmp_path):
    d = tmp_path / "reports" / "half"
    d.mkdir(parents=True)
    (d / "summary.json").write_text(json.dumps({"attack_off": {"summary": {"n": 1}, "runs": []}}))
    with pytest.raises(ValueError, match="not a finished attack run"):
        publish("half", "m", tmp_path / "reports", tmp_path / "results")


def test_attack_rows_survive_missing_folder(tmp_path):
    assert R.attack_rows(tmp_path / "none") == []
