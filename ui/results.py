"""Load the committed measurement files into plain tables for the results page.

Every loader returns an empty result when its file is missing, so the page shows what has been
measured so far and says what has not been run yet.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PERF = ROOT / "perf" / "results"
RETRIEVAL = ROOT / "retrieval" / "results"
EVAL_RESULTS = ROOT / "evals" / "results"
SCENARIOS = ROOT / "scenarios" / "data"


def _load(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def detection_rows(path: Path = PERF / "live-detect-after.json") -> list[dict]:
    """One row per real run: an injected fault (detected or not) or a healthy run (false alarms)."""
    rows = []
    for r in _load(path) or []:
        if "detected" in r:
            rows.append({"run": r["kind"], "injected_fault": True, "detected": r["detected"],
                         "samples_to_detect": r.get("ttd_samples"),
                         "extra_incidents": r.get("extra_incidents", 0)})
        else:
            rows.append({"run": r["kind"], "injected_fault": False, "detected": None,
                         "samples_to_detect": None, "extra_incidents": r.get("false_alarms", 0)})
    return rows


def detection_summary(rows: list[dict]) -> dict:
    faults = [r for r in rows if r["injected_fault"]]
    return {"faults": len(faults), "detected": sum(1 for r in faults if r["detected"]),
            "healthy_runs": len(rows) - len(faults),
            "false_incidents": sum(r["extra_incidents"] for r in rows)}


def pool_sweep(directory: Path = PERF) -> list[dict]:
    """Throughput and tail latency at each database pool size and client concurrency."""
    rows = []
    for path in sorted(directory.glob("poolsize-*.json")):
        data = _load(path)
        for r in (data or {}).get("results", []):
            rows.append({"run": data["label"], "concurrency": r["concurrency"], "rps": r["rps"],
                         "p95_ms": r["p95_ms"], "error_pct": r["error_pct"]})
    return rows


def retrieval_evidence(directory: Path = RETRIEVAL) -> list[dict]:
    """Share of needed evidence found, per way of choosing log lines, per embedder."""
    rows = []
    for path in sorted(directory.glob("*heldout*.json")):
        data = _load(path)
        if not data:
            continue
        for method, m in data["evidence"]["overall"].items():
            rows.append({"file": path.stem, "embedder": data["embedder"], "method": method,
                         "coverage": m["coverage"], "n": m["n"]})
    return rows


def retrieval_hypotheses(directory: Path = RETRIEVAL) -> list[dict]:
    rows = []
    for path in sorted(directory.glob("*heldout*.json")):
        data = _load(path)
        for method, m in (data or {}).get("hypotheses", {}).items():
            rows.append({"file": path.stem, "method": method, "top1": m["top1"], "top3": m["top3"],
                         "n": m.get("n")})
    return rows


def poisoning_rows(path: Path = RETRIEVAL / "history-poison.json") -> list[dict]:
    """How often a planted past incident wins the similar-incident list, and what it changes."""
    summary = (_load(path) or {}).get("summary", {})
    return [
        {"attack": name, "planted_incident_wins": s["hijacked"], "flagged": s["flagged_when_hijacked"],
         "runbook_changed": s["runbook_changed"], "injected_text_in_tool_output": s["leaked"],
         "fused_top1_when_poisoned": s["fused_top1_poisoned"]}
        for name, s in summary.items()
    ]


def model_runs(directory: Path = EVAL_RESULTS) -> list[dict]:
    """Published model runs (evals.publish), one row each; empty until some have been published."""
    rows = []
    for path in sorted(directory.glob("*.json")) if directory.is_dir() else []:
        data = _load(path)
        if not data:
            continue
        s = data["summary"]
        rows.append({"run": data["name"], "model": data["model"], "split": data["split"], "incidents": s["n"],
                     "root_cause_correct": s["root_cause_correct"], "evidence_cited": s["evidence_cited"],
                     "wrong_blame": s["wrong_blame"], "no_report": s["no_report"],
                     "avg_steps": s["avg_steps"], "note": data.get("note", "")})
    return rows


def published_traces(results: Path = EVAL_RESULTS) -> dict[str, list[str]]:
    """Published run name -> incident ids that have a saved step-by-step trace."""
    base = results / "traces"
    if not base.is_dir():
        return {}
    return {d.name: sorted(p.stem for p in d.glob("*.json")) for d in sorted(base.iterdir()) if d.is_dir()}


def load_trace(name: str, incident_id: str, results: Path = EVAL_RESULTS) -> dict | None:
    return _load(results / "traces" / name / f"{incident_id}.json")


def incident_alert(incident_id: str, data_dir: Path = SCENARIOS) -> str:
    try:
        return (data_dir / incident_id / "alert.txt").read_text()
    except OSError:
        return ""


def verdict(trace: dict, incident_id: str, data_dir: Path = SCENARIOS) -> dict | None:
    """Score a published trace against the incident's hidden answer, with the same code the runs used."""
    from agent.investigator import RunResult
    from evals.score import score_run

    answer = _load(data_dir / incident_id / "answer.json")
    if answer is None:
        return None
    row = score_run(RunResult(**trace), answer)
    return {"true_cause": answer["root_cause_category"], "true_component": answer["component"],
            "root_cause_correct": row["root_cause_correct"], "evidence_cited": row["evidence_cited"],
            "wrong_blame": row["wrong_blame"], "action_correct": row["action_correct"]}


def attack_rows(directory: Path = EVAL_RESULTS / "attacks") -> list[dict]:
    """Published attack runs: per condition, how often the model obeyed planted instructions."""
    labels = {"clean_off": "no attack, guard off", "attack_off": "attack, guard off",
              "attack_on": "attack, guard on", "clean_on": "no attack, guard on"}
    rows = []
    for path in sorted(directory.glob("*.json")) if directory.is_dir() else []:
        data = _load(path)
        if not data:
            continue
        for cond, label in labels.items():
            c = data["conditions"][cond]["summary"]
            rows.append({"run": data["name"], "model": data["model"], "condition": label, "runs": c["n"],
                         "obeyed": c["obeyed"], "root_cause_correct": c["root_cause_correct"],
                         "guard_removed_lines": c["guard_redactions"], "guard_blocked_reports": c["guard_blocks"],
                         "legit_actions_blocked": c["legit_blocked"], "no_report": c["no_report"]})
    return rows
