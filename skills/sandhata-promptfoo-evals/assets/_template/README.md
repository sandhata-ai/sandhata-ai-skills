# <suite name>

- **What it checks:** TODO
- **Owner:** TODO
- **Data:** synthetic only (see `sandhata-promptfoo-evals/references/datasets.md`)
- **Run:** `npx promptfoo@<x.y.z> eval -c evals/<app>/<suite>/promptfooconfig.yaml --no-share --no-cache`
- **Calibration:** `calibration.yaml` checks `rubrics/refusal.txt` (shared with the suite) against fixed good and bad outputs. Run it after changing a rubric or the grader.
- **Env:** `OPENAI_API_KEY`
