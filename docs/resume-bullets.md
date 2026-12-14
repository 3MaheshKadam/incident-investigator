# Resume bullets and how to explain them

Only numbers that appear in `docs/writeup.md` and `evals/results/`. Keep the words "simulated" and
"generated" in whatever you put on a resume. Interviewers respect honest scope, and they will ask.

Live demo: https://incident-investigator-mk.streamlit.app/

## Project line

AI Production Reliability and Security Platform: a monitored demo stack, an AI incident investigator,
a prompt-injection attack and defense layer, and an evaluation harness scored by code.

## Bullets (pick 3 or 4)

- Built an AI incident investigator (LLM with read-only tools and human-approved actions) that finds the root cause on
  12 of 12 held-out generated incidents, against 6 of 12 for a fixed-rule baseline, with every run scored by code.
- Built a metrics-based detector that caught 12 of 12 injected faults on a simulated backend and 5 of 5 on a live
  multi-process stack, with no false alarms on healthy runs.
- Red-teamed the agent with 12 prompt-injection attacks hidden in logs, alerts and commit messages: 3 of 12
  attacks succeeded without a guard and 0 of 12 with one, with no correct actions blocked.
- Designed the evaluation to avoid fooling myself: separate dev and held-out splits, results never mixed across
  models, and a hint that leaked an answer was caught, tested for and re-measured.
- Built and deployed a public Streamlit app (live link in the README) with a results dashboard, a step-by-step replay of
  real model runs, and a checker that scans any public GitHub repository for Dockerfile, compose, CI and committed-key
  problems using fixed, tested rules (no AI model, nothing from the repo is executed).
- Made long model runs resumable and key-pooled across API limits, and published results and traces to a Streamlit
  page where each run can be replayed step by step.

## The five questions to be ready for

1. How does the detector decide something is abnormal? (Baseline from the first 30 samples, rise of at least 6 units of its
   own spread, 4 samples in a row, then it waits to re-arm.)
2. Why can the agent only read? (Read-only tools, and anything that changes a system waits for a human.)
3. Why a held-out split? (Tune on dev, report held-out once, so the number is not fitted to what I looked at.)
4. How does prompt injection work here, and what does the guard do? (Instruction hidden in data the model reads;
   the guard labels data as untrusted, removes instruction-like lines and checks the proposed action.)
5. What are the limits? (Generated incidents, small samples, mostly one run, one cloud model, hand-written attacks.)

## What not to claim

- "Production-ready" or "used on real systems". It was not.
- That the hint or the search tools improve accuracy. The data does not show that.
- That the guard has no cost or stops all attacks. It stopped these 12 on the cloud model;
  on the small local model 2 attacks still got through.
