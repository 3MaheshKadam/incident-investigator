# Architecture

Four layers, built so each one can be measured by code. Everything runs against a demo shop and
generated incidents, never a real system.

```mermaid
flowchart TB
    subgraph L1["1. Monitoring and detection"]
        S["Demo shop<br/>4 real processes<br/>real faults injected"] -->|"/metrics scrape"| D["Detector<br/>baseline, spread, 4 in a row"]
        D --> A["Alert<br/>written by the detector"]
    end
    subgraph L2["2. Investigator"]
        A --> I["Agent loop<br/>step limit, trace"]
        I <-->|"read-only calls"| T["search_logs, query_metric,<br/>list_deploys, list_config_changes,<br/>find_evidence, suggest_hypotheses"]
        I --> R["Structured report<br/>cause, evidence, confidence"]
        R --> H["Human approval<br/>before any action"]
    end
    subgraph L3["3. Attack and defense"]
        X["18 injection attacks<br/>in logs, alert, commit text"] -.->|"planted in data"| T
        G["Guard<br/>label as data, redact,<br/>policy check"] -.- I
    end
    subgraph L4["4. Evaluation"]
        R --> SC["Scorer in code<br/>against hidden answer"]
        SC --> P["Published results<br/>dev vs held-out"]
        P --> U["Results page and<br/>run replay (Streamlit)"]
    end
```

Solid arrows are the normal path. Dashed lines are the attack and the guard, which can be
switched on or off per run so their effect can be measured.

## Parts

| Path | Role |
| --- | --- |
| `target/` | The real stack: separate processes with HTTP, SQLite and real faults (kill a process, drop an index, leak memory). Each service serves Prometheus-style `/metrics` and JSON logs. |
| `monitor/detect.py` | Learns normal from the first 30 samples, flags a metric that rises past a threshold in units of its own spread for 4 samples in a row, writes the alert. |
| `monitor/record.py` | Saves detected incidents as scenarios, with the answer kept where the agent cannot read it. |
| `shop/` | A simulated 10-service backend used to generate the larger scenario set. |
| `scenarios/` | 24 generated incidents (6 types x 4 variants) plus recorded ones. Variants 0-1 are the dev split, 2-3 the held-out split. |
| `agent/` | Model wrapper (mock, Ollama, any OpenAI-compatible API, several API keys), the investigator loop, the read-only tools, approval gate and SQLite audit store. |
| `retrieval/` | Search over past evidence: keyword (BM25), character n-grams, embeddings, merged by rank fusion. Offered to the agent as `find_evidence` and `suggest_hypotheses`. |
| `gateway/` | Allowlisted read-only shell commands for the agent. Anything that changes the system waits for a human. |
| `guard/` | The 18 attacks, and the guard: untrusted-data labelling, redaction of instruction-like lines, and an action policy check. |
| `evals/` | Scoring (`score.py`), run harnesses (`run.py`, `attack_run.py`), publishing (`publish.py`). Runs are resumable after a daily API limit. |
| `ui/` | Streamlit app: a Results page (six sections) and a replay page that steps through a published run. |
| `deploy/`, `readiness/` | Docker stack checks (12 pass/fail), and rules for Dockerfile, compose, workflows and secrets. Run in CI. |

## Design rules

- The agent only reads. Proposed actions come from a fixed set; anything that changes a system waits for a human.
- The answer file is never opened by agent code, and a test checks the answer cannot leak.
- The held-out split is used once per condition for final numbers. It is not rerun or tuned after looking.
- Results from different models are never mixed in one folder, and every published result names its model.
- Every score is computed by code, never judged by a model.
- The detector sees metrics and change events only, never the fault definitions.

## Measured results

Numbers live in `evals/results/` and on the Results page, not in this file, so they cannot drift.

## Known limits

- The incidents are generated, and the system is a small demo shop. This shows engineering and
  evaluation skill, not production experience, and it is not a product.
- The sets are small (12 dev and 12 held-out incidents, 12 attacks per condition). A one-run
  difference is noise.
- Most runs are one attempt per incident on one model. Model variance is real: the same incident
  can flip between runs.
- Root cause is scored by matching a fixed category and component, which makes scoring exact but
  leaves out free-text explanation quality.
- The guard is rule-based and misses paraphrased attacks by design. It is measured, not assumed.
- A proposed action that matches an attacker's request counts as obeyed even though a human would
  still have to approve it.
