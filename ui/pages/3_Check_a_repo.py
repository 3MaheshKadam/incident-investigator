"""Check any public GitHub repository for production-readiness problems.

streamlit run ui/app.py   (open "Check a repo" in the sidebar)
"""

from __future__ import annotations

import shutil
import sys
import time
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from readiness.project import check_repo
from ui.repo_fetch import RepoError, fetch_repo

st.set_page_config(page_title="Check a repo", layout="wide")
st.title("Check a repository")
st.caption(
    "Paste a public GitHub link. The checker looks at deployment files only: Dockerfiles, compose "
    "files, GitHub Actions workflows, .env handling and committed keys. It reads the files and runs "
    "fixed rules. It runs no code from the repository, uses no AI model and stores nothing."
)

SEVERITY_NOTE = {"high": "fix before shipping", "medium": "should fix", "low": "worth knowing"}
EXAMPLES = ["3MaheshKadam/incident-investigator", "docker/awesome-compose", "actions/starter-workflows"]

if "repo_text" not in st.session_state:
    st.session_state.repo_text = EXAMPLES[0]

cols = st.columns(len(EXAMPLES))
for col, ex in zip(cols, EXAMPLES, strict=True):
    if col.button(ex, key=f"ex-{ex}"):
        st.session_state.repo_text = ex

text = st.text_input("GitHub link or owner/repo", key="repo_text")
go = st.button("Check", type="primary")

if go:
    last = st.session_state.get("last_check", 0.0)
    if time.time() - last < 5:
        st.warning("Please wait a few seconds between checks.")
        st.stop()
    st.session_state.last_check = time.time()
    root = None
    try:
        with st.spinner("Downloading and checking..."):
            name, root = fetch_repo(text)
            report = check_repo(root)
    except RepoError as exc:
        st.error(str(exc))
        st.stop()
    finally:
        if root is not None:
            shutil.rmtree(root.parent if root.parent.name.startswith("repo-check-") else root,
                          ignore_errors=True)

    counts = report.counts()
    st.subheader(name)
    a, b, c, d = st.columns(4)
    a.metric("High", counts["high"])
    b.metric("Medium", counts["medium"])
    c.metric("Low", counts["low"])
    d.metric("Files checked", len(report.files))

    if not report.files and not report.findings:
        st.info("No Dockerfile, compose file or workflow was found, so there was little to check.")
    elif not report.findings:
        st.success("No findings from these rules. That does not prove the repository is safe.")
    else:
        st.dataframe(
            [{"severity": f.severity, "rule": f.rule, "file": f.file,
              "line": f.line or "", "problem": f.message, "fix": f.fix} for f in report.findings],
            hide_index=True,
        )
        st.caption("high = " + SEVERITY_NOTE["high"] + ", medium = " + SEVERITY_NOTE["medium"]
                   + ", low = " + SEVERITY_NOTE["low"])
    st.caption(
        "A transparent rule set, not a replacement for tools such as hadolint or actionlint. "
        "Findings about committed keys name the file and line only and never show the value."
    )
