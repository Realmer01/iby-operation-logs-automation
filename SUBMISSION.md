# Submission overview

`README.md` and `DATA_SCHEMA.md` are the client-provided assignment spec
(unmodified). This file is the candidate-added map of everything built
in response to it.

## Start here

- **`report/FINAL_REPORT.md`** — Step 2 analysis, ranked automation
  candidates with reasoning, Step 3 rationale (scope, implementation
  form, rejected alternatives), remaining manual work and realistic
  impact, risks and mitigations, time allocation. This is the primary
  document to read.
- **`WORKLOG.md`** — day-by-day account: what was tried, what didn't
  work (idle-gap segmentation, hub-app-only segmentation, a disk-space
  failure during Step 3), and why each decision was made.
- **`segments.jsonl`** — the required Step 1 deliverable: one line per
  recovered work segment for every Dataset B session.

## Repo layout

```
src/segmenter.py        boundary detection (Step 1)
src/labeler.py           process labeling via clustering (Step 1)
src/loader.py             shared event-loading utilities
scripts/                 calibration, evaluation, and pipeline-runner scripts
automation/              Step 3 prototype (confirmation-note generation engine)
tests/                   unit tests for the three modules above
report/                  final report + Step 2 aggregate stats
segments.jsonl           Step 1 deliverable
requirements.txt          scikit-learn (the only third-party dependency)
```

## Reproducing everything

```
pip install -r requirements.txt

# Step 1: calibrate + regenerate the deliverable
python scripts/evaluate_segmenter.py          # boundary F1 + interval IoU + baselines, vs Dataset A
python scripts/evaluate_labeler.py            # label purity against Dataset A's true process codes
python scripts/evaluate_label_consistency.py  # same-label rate across interrupted (split) executions
python scripts/run_dataset_b.py               # produces segments.jsonl
python scripts/validate_segments.py           # schema/consistency check on segments.jsonl

# Step 2: analysis behind the ranked candidates in the final report
python scripts/analyze_dataset_b.py
python scripts/measure_automation_opportunity.py   # sizes what Step 3 targets vs what it doesn't

# Step 3: the automation prototype
python automation/demo_run.py

# tests (stdlib unittest, no extra dependency)
python -m unittest discover -s tests -v
```

`scripts/run_dataset_b.py` is deterministic — re-running it reproduces
the committed `segments.jsonl` bit-for-bit (verified before submission).

Note: `dataset_a/` and `dataset_b/` are the client-provided raw logs
(~13GB) and are `.gitignore`'d rather than committed — see the note in
`.gitignore`. All scripts above expect them present locally at the repo
root, exactly as provided.
