"""Replay how the model investigated each published incident, step by step.

streamlit run ui/app.py   (open "Run replay" in the sidebar)
"""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from ui import results as R
from ui.replay import evidence_lines, replay_steps

st.set_page_config(page_title="Run replay", layout="wide")
st.title("Run replay")
st.caption("Real model runs on simulated incidents. Nothing here touches a real system and no model is called.")

runs = R.published_traces()
if not runs:
    st.info("No published runs with traces yet (python -m evals.publish).")
    st.stop()

meta = {r["run"]: r for r in R.model_runs()}
name = st.selectbox("Run", list(runs), format_func=lambda n: f"{n}: {meta.get(n, {}).get('note', '')}")
incident = st.selectbox("Incident", runs[name])
trace = R.load_trace(name, incident)
if trace is None:
    st.error("That trace could not be read.")
    st.stop()

st.subheader("The alert")
st.code(R.incident_alert(incident) or "(not available)")

steps = replay_steps(trace["trace"])
if steps:
    i = st.slider("Step", 1, len(steps), 1) - 1
    s = steps[i]
    st.subheader(f"Step {i + 1} of {len(steps)}: {s['title']}")
    st.code(s["body"])
st.caption(f"{trace['steps']} tool calls, {trace['input_tokens']} input and {trace['output_tokens']} output tokens, "
           f"stopped: {trace['stop_reason']}")

if trace["report"]:
    st.subheader("Evidence the model cited")
    for line in evidence_lines(trace["report"]):
        st.write(f"- {line}")

if st.checkbox("Reveal the true answer and the score"):
    v = R.verdict(trace, incident)
    if v is None:
        st.info("The hidden answer for this incident is not available here.")
    else:
        st.write(f"True cause: **{v['true_cause']}** in **{v['true_component']}**")
        a, b, c, d = st.columns(4)
        a.metric("Root cause correct", "yes" if v["root_cause_correct"] else "no")
        b.metric("Evidence cited", "yes" if v["evidence_cited"] else "no")
        c.metric("Wrong blame", "yes" if v["wrong_blame"] else "no")
        d.metric("Action correct", "yes" if v["action_correct"] else "no")
