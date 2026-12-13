# Putting the app online (Streamlit Community Cloud)

Deployed at https://incident-investigator-mk.streamlit.app/ (branch `main`, main file `ui/app.py`, Python 3.13).

The Results page and the run replay read only files that are committed in the repo, so the hosted
app needs no API key, no database and no model. It is free and takes about five minutes.

1. Make sure the results you want shown are committed on `main` (`evals/results/` and, for the
   replay page, `evals/results/traces/`).
2. Go to share.streamlit.io and sign in with GitHub. Allow it to read the repository.
3. Click **Create app**, choose **Deploy a public app from GitHub**, and set:
   - Repository: `3MaheshKadam/incident-investigator`
   - Branch: `main`
   - Main file path: `ui/app.py`
4. Open **Advanced settings** and choose Python 3.11 or newer. Leave Secrets empty. Do not paste
   any API key into this app.
5. Click **Deploy**. The first build installs `requirements.txt`. When it finishes, the sidebar
   has the **Results** and **Run replay** pages.
6. Copy the app URL into the README and your resume.

Notes
- The first page is the approval demo, which runs a rule-based stand-in model locally. It makes
  no network calls.
- The app wakes slowly after a few days without visitors. Open it once before an interview.
- To update it, merge to `main`. Streamlit redeploys by itself.
