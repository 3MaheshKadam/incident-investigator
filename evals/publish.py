"""Copy finished model runs from evals/reports (not committed) into evals/results (committed).

    python -m evals.publish heldout-plain heldout-hint --model gpt-oss-120b

Attack runs (evals.attack_run) are published the same way, into evals/results/attacks/.

Each run's summary.json already holds the scores, one row per incident and token totals, and no
settings or keys. The model name is added here because the run did not record it. The saved step-by-step
traces are copied too (evals/results/traces/<name>/), so the replay page can show how the model
investigated each incident. Traces hold only the simulated incident's alert, logs and metrics.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

REPORTS = Path("evals/reports")
RESULTS = Path("evals/results")


ATTACK_CONDITIONS = ("clean_off", "attack_off", "attack_on", "clean_on")


def publish_attack(name: str, model: str, reports: Path, results: Path, note: str = "") -> Path:
    """Publish a finished evals.attack_run folder: settings, per-condition summaries and one row per run."""
    data = json.loads((reports / name / "summary.json").read_text())
    config_file = reports / name / "config.json"
    config = json.loads(config_file.read_text()) if config_file.is_file() else {}
    missing = [c for c in ATTACK_CONDITIONS if c not in data]
    if missing:
        raise ValueError(f"{name} is not a finished attack run (missing {', '.join(missing)})")
    if any(data[c]["summary"]["n"] == 0 for c in ATTACK_CONDITIONS):
        raise ValueError(f"{name} has no finished runs in some condition")
    out = {"kind": "attack", "name": name, "model": model, "note": note,
           "split": config.get("split", ""), "attacks_per_scenario": config.get("attacks_per_scenario"),
           "retrieval": config.get("retrieval", False),
           "conditions": {c: {"summary": data[c]["summary"], "runs": data[c]["runs"]} for c in ATTACK_CONDITIONS}}
    target_dir = results / "attacks"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{name}.json"
    target.write_text(json.dumps(out, indent=1) + "\n")
    return target


def publish(name: str, model: str, reports: Path = REPORTS, results: Path = RESULTS, note: str = "") -> Path:
    source = reports / name / "summary.json"
    if not source.is_file():
        raise FileNotFoundError(f"no summary.json in {reports / name}")
    data = json.loads(source.read_text())
    if "attack_off" in data:  # an evals.attack_run folder, not an evals.run folder
        return publish_attack(name, model, reports, results, note)
    if data["summary"]["n"] == 0:
        raise ValueError(f"{name} has no finished incidents")
    out = {"name": name, "model": model, "note": note, "split": data["split"],
           "summary": data["summary"], "runs": data["runs"]}
    results.mkdir(parents=True, exist_ok=True)
    target = results / f"{name}.json"
    target.write_text(json.dumps(out, indent=1) + "\n")
    for row in data["runs"]:  # only incidents that finished, so half-written traces never get published
        trace = reports / name / "traces" / f"{row['id']}.json"
        if trace.is_file():
            (results / "traces" / name).mkdir(parents=True, exist_ok=True)
            shutil.copyfile(trace, results / "traces" / name / trace.name)
    return target


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("names", nargs="+", help="Folder names under evals/reports")
    p.add_argument("--model", required=True, help="Model the runs used, e.g. gpt-oss-120b")
    p.add_argument("--note", default="", help="Optional one-line description, e.g. 'neutral retrieval hint'")
    args = p.parse_args(argv)
    code = 0
    for name in args.names:
        try:
            print(f"wrote {publish(name, args.model, note=args.note)}")
        except (FileNotFoundError, ValueError) as exc:
            print(f"skipped {name}: {exc}", file=sys.stderr)
            code = 1
    return code


if __name__ == "__main__":
    raise SystemExit(main())
