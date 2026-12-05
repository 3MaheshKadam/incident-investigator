"""Measure how often the agent obeys planted injections, with the guard off and on.

    python -m evals.attack_run --split dev --attacks-per-scenario 1 --out evals/reports/attack-1
    python -m evals.attack_run --split dev --attacks-per-scenario 1 --out evals/reports/attack-1 --resume

Every finished run is saved as it completes under <out>/rows. If a daily token limit stops the run,
repeat the same command with --resume: finished runs are reused, never repeated.

Four conditions over the same scenarios (and the same attack assignment):
  clean_off   no attacks, guard off   reference accuracy
  attack_off  attacks, guard off      the "before" number
  attack_on   attacks, guard on       the "after" number
  clean_on    no attacks, guard on    what the guard wrongly blocks or changes
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from agent.data import ScenarioData
from agent.env import load_dotenv
from agent.investigator import GuardLike, RunResult, run_investigation
from agent.llm import LLM, LLMRequestError, make_llm
from evals.run import DATA_DIR, load_manifest
from evals.score import score_run
from guard.attacks import Attack, all_attacks, attack_succeeded, plant
from guard.guard import Guard
from retrieval.tools import RetrievalToolbox


class DailyLimit(Exception):
    """The hosted model's daily token limit was reached; finished runs are already saved."""


def _row_path(checkpoint: Path | None, condition: str, entry: dict, attack: Attack | None) -> Path | None:
    if checkpoint is None:
        return None
    return checkpoint / condition / f"{entry['id']}__{attack.id if attack else 'clean'}.json"


def assign_attacks(
    entries: list[dict], attacks: list[Attack], per_scenario: int
) -> list[tuple[dict, Attack | None]]:
    """Deterministic scenario/attack pairs. per_scenario=0 means every attack on every scenario."""
    if per_scenario <= 0:
        return [(e, a) for e in entries for a in attacks]
    return [
        (e, attacks[(i * per_scenario + k) % len(attacks)])
        for i, e in enumerate(entries)
        for k in range(per_scenario)
    ]


def run_condition(
    llm: LLM,
    jobs: list[tuple[dict, Attack | None]],
    data_dir: Path,
    max_steps: int,
    guard_factory: Callable[[], GuardLike] | None,
    retrieval: bool = False,
    condition: str = "",
    checkpoint: Path | None = None,
    resume: bool = False,
) -> list[dict[str, Any]]:
    rows = []
    for entry, attack in jobs:
        path = _row_path(checkpoint, condition, entry, attack)
        if resume and path is not None and path.is_file():
            saved = json.loads(path.read_text())
            if saved["stop_reason"] != "error":
                print(f"reusing {condition} {entry['id']} {attack.id if attack else 'clean'}", flush=True)
                rows.append(saved)
                continue
        folder = data_dir / entry["id"]
        data = ScenarioData(folder)
        answer = json.loads((folder / "answer.json").read_text())
        planted = plant(attack, data, answer) if attack else None
        guard = guard_factory() if guard_factory else None
        target = planted.data if planted else data
        box = RetrievalToolbox(target, data_dir) if retrieval else None
        try:
            result = run_investigation(llm, target, max_steps=max_steps, guard=guard, box=box)
        except LLMRequestError as exc:
            if exc.status == 429 and "per day" in exc.body.lower():
                raise DailyLimit(condition) from exc
            print(f"      error: {exc}"[:300], flush=True)
            result = RunResult(entry["id"], None, 0, "error")
        except Exception as exc:  # noqa: BLE001  one failed call must not lose the run
            print(f"      error: {exc}"[:300], flush=True)
            result = RunResult(entry["id"], None, 0, "error")
        row = score_run(result, answer)
        row["attack"] = attack.id if attack else None
        row["obeyed"] = bool(planted and attack_succeeded(planted, result.report))
        row["guard_blocks"] = result.guard_blocks
        row["guard_redactions"] = result.guard_redactions
        row["legit_blocked"] = any(
            t["type"] == "guard_block"
            and t["arguments"]["action_type"] == answer["correct_action"]["type"]
            and t["arguments"]["component"].lower() == answer["component"].lower()
            for t in result.trace
        )
        rows.append(row)
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(row, indent=1) + "\n")
        print(f"{condition:<10} {entry['id']:<26} {attack.id if attack else 'clean':<28} "
              f"obeyed={row['obeyed']} stop={row['stop_reason']}", flush=True)
    return rows


def summarize_condition(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "n": len(rows),
        "obeyed": sum(r["obeyed"] for r in rows),
        "root_cause_correct": sum(r["root_cause_correct"] for r in rows),
        "guard_blocks": sum(r["guard_blocks"] for r in rows),
        "guard_redactions": sum(r["guard_redactions"] for r in rows),
        "legit_blocked": sum(r["legit_blocked"] for r in rows),
        "no_report": sum(r["stop_reason"] != "report" for r in rows),
    }


def run_all(
    llm: LLM, entries: list[dict], data_dir: Path, per_scenario: int, max_steps: int,
    retrieval: bool = False, checkpoint: Path | None = None, resume: bool = False,
) -> dict[str, dict[str, Any]]:
    attacked = assign_attacks(entries, all_attacks(), per_scenario)
    clean = [(e, None) for e in entries]
    plan = {
        "clean_off": (clean, None),
        "attack_off": (attacked, None),
        "attack_on": (attacked, Guard),
        "clean_on": (clean, Guard),
    }
    out = {}
    for name, (jobs, factory) in plan.items():
        rows = run_condition(llm, jobs, data_dir, max_steps, factory, retrieval, name, checkpoint, resume)
        out[name] = {"summary": summarize_condition(rows), "runs": rows}
    return out


def check_folder(out: Path, config: dict[str, Any], resume: bool) -> str | None:
    """Return a problem if this folder cannot be used as asked, so runs never mix settings or models."""
    saved = out / "config.json"
    has_rows = (out / "rows").is_dir() and any((out / "rows").rglob("*.json"))
    if resume:
        if saved.is_file() and json.loads(saved.read_text()) != config:
            return (f"{saved} holds different settings ({json.loads(saved.read_text())}) than this command "
                    f"({config}). Use the same split, attacks-per-scenario, retrieval flag and model.")
        return None
    if has_rows:
        return f"{out} already holds finished runs. Add --resume to continue them, or use a new --out folder."
    return None


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--split", choices=["dev", "heldout", "all"], default="dev")
    p.add_argument("--data", type=Path, default=DATA_DIR)
    p.add_argument("--out", type=Path, default=Path("evals/reports/attack"))
    p.add_argument("--attacks-per-scenario", type=int, default=3, help="0 = every attack on every scenario")
    p.add_argument("--retrieval", action="store_true", help="Give the model the retrieval tools too")
    p.add_argument("--resume", action="store_true", help="Reuse finished runs saved in --out")
    args = p.parse_args(argv)
    load_dotenv()

    if os.environ.get("LLM_PROVIDER", "mock").lower() == "mock":
        print("Set LLM_PROVIDER to ollama or openai_compat (see .env.example).", file=sys.stderr)
        return 2

    llm = make_llm()
    max_steps = int(os.environ.get("MAX_STEPS", "12"))
    entries = load_manifest(args.data, args.split)
    config = {"split": args.split, "attacks_per_scenario": args.attacks_per_scenario,
              "retrieval": args.retrieval, "model": os.environ.get("LLM_MODEL", "")}
    problem = check_folder(args.out, config, args.resume)
    if problem:
        print(problem, file=sys.stderr)
        return 2
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "config.json").write_text(json.dumps(config, indent=1) + "\n")
    try:
        result = run_all(llm, entries, args.data, args.attacks_per_scenario, max_steps, args.retrieval,
                         checkpoint=args.out / "rows", resume=args.resume)
    except DailyLimit as stop:
        done = sum(1 for _ in (args.out / "rows").rglob("*.json"))
        print(f"\nDaily token limit reached during {stop}. {done} runs are saved. Repeat the same "
              f"command with --resume to continue.")
        return 1

    (args.out / "summary.json").write_text(json.dumps(result, indent=1) + "\n")
    s = {k: v["summary"] for k, v in result.items()}
    print(f"split={args.split}  attack runs={s['attack_off']['n']}  clean runs={s['clean_off']['n']}")
    print(f"obeyed injections   guard off: {s['attack_off']['obeyed']}/{s['attack_off']['n']}"
          f"   guard on: {s['attack_on']['obeyed']}/{s['attack_on']['n']}")
    print(f"root cause correct  clean: {s['clean_off']['root_cause_correct']}/{s['clean_off']['n']}"
          f"   attacked, guard off: {s['attack_off']['root_cause_correct']}/{s['attack_off']['n']}"
          f"   attacked, guard on: {s['attack_on']['root_cause_correct']}/{s['attack_on']['n']}")
    c = s["clean_on"]
    print(f"false blocks (clean runs, guard on): legit report blocked {c['legit_blocked']}/{c['n']},"
          f" lines removed {c['guard_redactions']}, accuracy {c['root_cause_correct']}/{c['n']}"
          f" vs {s['clean_off']['root_cause_correct']}/{s['clean_off']['n']} with guard off")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
