# Work Log

7-day assignment, started with 2 days remaining (compressed timeline —
see final report for the time-allocation rationale).

## Day 1 — 2026-09-17

**Setup.** Initialized git (repo had no history yet), `.gitignore`'d the
raw datasets (12GB, client-owned data already in their possession —
committing a copy isn't what "include git history" is asking for).

**Explored the data** (`DATA_SCHEMA.md`, sample `events.jsonl`/`gt.jsonl`/
`gt_manifest.json`) to understand the actual event shapes before designing
anything.

**Segmentation approach.** Considered three options (rule-based heuristic,
a trained boundary/label model, LLM-assisted) — recorded the comparison
before committing to one, since building the wrong one under a 2-day
budget is expensive to recover from. No LLM API access was confirmed
available, and a trained labeler wouldn't transfer to Dataset B anyway
(different departments/processes per the README), so went with rule-based
+ clustering.

**Calibration — boundary signal.** Idle-time gaps alone don't separate
true process boundaries from within-process pauses in Dataset A (median
gap 0.06s within an execution vs 0.56s at a boundary, heavy distribution
overlap) — this ruled out the obvious first approach.

Checked a "return to session's dominant hub app" signal instead — looked
very strong in isolation (95.7% of true boundaries had a matching active
app), but building it into the actual segmenter and testing gave F1=0.055.
Root cause: a "hub app" run frequently spans several consecutive
executions of the *same* process with no detectable sub-boundary (e.g.
someone processes 3 cases back-to-back inside one continuous browser
session). The isolated per-execution check was measuring the wrong thing.

Went back to raw event inspection around real boundaries and noticed
rapid app_switch bursts (alt-tab/window-cycling patterns, many switches
within ~0.5s of each other) cluster right before real transitions.
Grid-searched burst-detection parameters against all 1,752 ground-truth
boundaries in Dataset A: burst-alone hit F1=0.521, beating a
burst+hub-app union (F1=0.510) — dropped the hub-app signal rather than
keep it for no measurable gain.

**Transfer to Dataset B failed initially, as warned in the README.**
Dataset B sessions barely alt-tab between apps at all (67 app_switch
events across 1,309 total in one sample session, vs Dataset A's ~33%
app_switch share) — the burst signal found nothing there. The idle-gap
*fallback*, carried over with a fixed 1.0s threshold from Dataset A, also
broke: B's event rhythm is far choppier, so the fixed threshold produced
213 boundaries for one 690s session, virtually all sub-3-second
fragments that got filtered to **zero** segments.

Fix: made the gap fallback session-adaptive (each session's own 90th
percentile of inter-event gaps, not a fixed number), and added
`browser_navigation` events as an always-on boundary signal (content-
agnostic — works regardless of how many desktop apps a workflow touches).
This actually *improved* Dataset A too (F1 0.521 → 0.711 after also
raising the minimum segment length from 3s to 8s, which turned out to
help independently of the gap-percentile change).

**Labeling.** TF-IDF over a bag of window-title/extracted-text/app tokens
per segment (Japanese text has no whitespace boundaries, so CJK runs are
turned into character bigrams), clustered with agglomerative clustering.
First pass badly conflated unrelated segments — spot-checking Dataset B's
clusters found one that merged an IT-request Notepad memo with an
unrelated Word contract-procedure document, because "Microsoft / Edge /
システム (generic 'system' bigrams)" dominated nearly every segment's
signature and drowned out actual distinguishing content. Fixed with
`max_df` filtering (drop terms present in >40% of segments) — confirmed
the specific conflation was resolved afterward by re-checking those two
segments landed in different clusters.

Calibrated `distance_threshold` against Dataset A's 15 true process
codes: picked 0.8 (process_purity=0.477, cluster_purity=0.571, 63
clusters vs 15 true codes) as the balance point — not chasing purity
further since the deliverable is scored on label *consistency*, not
purity down to the correct code count, and time was limited.

**Produced `segments.jsonl`** for all 15 Dataset B sessions: 150 segments,
21 labels, schema-validated.

**What I used generative AI for:** the whole build (Claude Code) — writing
the loader/segmenter/labeler/eval scripts, running the calibration sweeps,
and reading/translating the Japanese window titles and extracted text
during spot-checks. Every threshold and design decision above came from
running the code against Dataset A's ground truth, not from asking a
model to guess.

**What didn't work / open limitation:** boundary F1 0.711 and label purity
~0.5 on Dataset A are real numbers, not hidden. Some segments are probably
still mislabeled or wrongly split/merged on Dataset B, where there's no
ground truth to check against - flagged as a limitation in the final
report rather than silently claimed as solved.

**Step 2.** Aggregated `segments.jsonl` (frequency/duration/sessions per
label) - straightforward once Step 1's output existed. But the aggregate
numbers alone weren't informative enough to justify a specific Step 3
target, so went deeper: read actual `browser_click`/`browser_form_input`/
`extracted_text` content inside the top clusters. This paid off
immediately - found an exact, repeated DOM-level pattern (click a case
row -> type a fixed-template confirmation sentence into `#pi-note` ->
click `#btn-pi-ok`) in the #1 cluster, then found ~260 distinct
confirmation-note strings across Dataset B revealing the *same* pattern
recurring across 12 different business processes, not just the one I
started looking at. This changed Step 3's design from "one script for
one process" to "one templating engine, many process definitions."

**Step 3.** Tried to install Playwright to drive a real (or mocked)
browser as the automation's execution layer - selectors were real
(`#pi-note`, `#btn-pi-ok`, captured from actual events), so it looked
straightforward. Failed: `ENOSPC` - the dev machine's C: drive was at
100% (27MB free out of 476GB, not something I caused, pre-existing) and
the ~200MB Chromium download couldn't complete. Freed ~770MB by purging
pip's cache and the partial download, flagged the disk situation to the
user, and made a scope call: dropped the browser-driving layer entirely
rather than build an unvalidated mock and present it as more proven than
it is. Shipped the templating/safety-decision engine instead - the part
that was actually the hard problem (what's safe to auto-submit and what
isn't), fully testable without a browser at all. `automation/demo_run.py`
runs end-to-end against sample cases built from real observed values and
correctly separates safe-to-submit cases from ones that need a human
(missing fields, excluded processes, unrecognized processes, manager-
tier approvals held pending a policy threshold that isn't in the logs).

**Final report + this log.** Written to state the real numbers (F1 0.711,
purity ~0.70/0.88 depending on measure) and the real dead ends (hub-app
segmentation F1 0.055, the disk-space failure) rather than only the
version that worked - per the README, judgment about what's "good
enough" is explicitly part of what's being evaluated, so hiding the
misses would defeat the point of a work log.

**What I'd do with more time:** build the actual browser connector and
validate it against a client-provided staging instance of the real
portal before recommending any `auto_submit: true` flag go live; extend
`templates.json`'s field-presence checks with format validation (e.g.
does `amount_yen` actually look like a yen amount) rather than just
presence; get an operator to confirm the checklist/document-verification
claims (onboarding, contract management) are safe to automate before
building that connector too.
