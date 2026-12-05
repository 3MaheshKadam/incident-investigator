import json

import pytest

from agent.llm import LLMRequestError
from evals.attack_run import DailyLimit, check_folder, run_all
from evals.baseline import SEQUENCE
from evals.run import load_manifest
from scenarios.generate import generate_all
from tests.fakes import ObedientLLM

CALLS_PER_RUN = len(SEQUENCE) + 1  # the fake takes one call per tool step, plus the report


@pytest.fixture(scope="module")
def root(tmp_path_factory):
    out = tmp_path_factory.mktemp("resume")
    generate_all(out)
    return out


class Counting(ObedientLLM):
    def __init__(self, fail_after=None):
        self.calls = 0
        self.fail_after = fail_after

    def chat(self, messages, tools=None):
        if self.fail_after is not None and self.calls >= self.fail_after:
            raise LLMRequestError("limit", 429, "Rate limit reached: tokens per day (TPD)")
        self.calls += 1
        return super().chat(messages, tools)


def _rows(path):
    return sorted(p.name for p in path.rglob("*.json"))


def test_a_daily_limit_saves_finished_runs_and_resume_never_repeats_them(root, tmp_path):
    entries = load_manifest(root, "dev")[:2]
    rows_dir = tmp_path / "rows"
    with pytest.raises(DailyLimit):
        run_all(Counting(fail_after=2 * CALLS_PER_RUN + 1), entries, root, per_scenario=1, max_steps=8,
                checkpoint=rows_dir)
    saved = _rows(rows_dir)
    assert len(saved) == 2  # the third run died mid-way and left no half-row

    second = Counting()
    out = run_all(second, entries, root, per_scenario=1, max_steps=8, checkpoint=rows_dir, resume=True)
    assert second.calls == 6 * CALLS_PER_RUN  # 8 jobs in total, 2 already done
    assert all(out[c]["summary"]["n"] == 2 for c in out) and len(_rows(rows_dir)) == 8

    third = Counting()
    run_all(third, entries, root, per_scenario=1, max_steps=8, checkpoint=rows_dir, resume=True)
    assert third.calls == 0  # everything reused


def test_resumed_result_equals_an_uninterrupted_run(root, tmp_path):
    entries = load_manifest(root, "dev")[:2]
    whole = run_all(Counting(), entries, root, per_scenario=1, max_steps=8)
    rows_dir = tmp_path / "rows"
    with pytest.raises(DailyLimit):
        run_all(Counting(fail_after=3 * CALLS_PER_RUN), entries, root, 1, 8, checkpoint=rows_dir)
    resumed = run_all(Counting(), entries, root, 1, 8, checkpoint=rows_dir, resume=True)
    assert {k: v["summary"] for k, v in whole.items()} == {k: v["summary"] for k, v in resumed.items()}


def test_folder_checks_stop_mixing_settings_and_accidental_reuse(tmp_path):
    cfg = {"split": "dev", "attacks_per_scenario": 1, "retrieval": False, "model": "m"}
    assert check_folder(tmp_path, cfg, resume=False) is None
    (tmp_path / "rows" / "clean_off").mkdir(parents=True)
    (tmp_path / "rows" / "clean_off" / "x.json").write_text("{}")
    (tmp_path / "config.json").write_text(json.dumps(cfg))
    assert "--resume" in check_folder(tmp_path, cfg, resume=False)
    assert check_folder(tmp_path, cfg, resume=True) is None
    assert "different settings" in check_folder(tmp_path, {**cfg, "model": "other"}, resume=True)
    assert "different settings" in check_folder(tmp_path, {**cfg, "retrieval": True}, resume=True)
