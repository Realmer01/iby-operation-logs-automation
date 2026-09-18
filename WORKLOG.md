# Work Log

7-day assignment, started with 2 days remaining (compressed timeline —
see final report for the time-allocation rationale).

## Day 1 — 2026-09-17

**Setup.** Initialized git (repo had no history yet), `.gitignore`'d the
raw datasets (12GB, client-owned data already in their possession —
committing a copy isn't what "include git history" is asking for).

**Explored the data** (`DATA_SCHEMA.md`, sample `events.jsonl`/`gt.jsonl`/
`gt_manifest.json`) to understand the actual event shapes before designing
anything. Two deliberate decisions from this pass, both still true in the
final code:
- **Never read `text_input_complete`.** `DATA_SCHEMA.md` flags it as
  unreliable (missing content on some entries, non-text-input events
  mixed in). Everywhere the pipeline needs on-screen text, it reads
  `context.extracted_text` and window titles instead - not a workaround
  bolted on later, just never touched the unreliable field to begin with.
- **Calibrate against `gt_manifest.json`, not raw `gt.jsonl`.**
  `DATA_SCHEMA.md` also flags `gt.jsonl`-specific quirks (duplicate
  `process_started` emissions, `process_switched_out` not always pairing
  with a start) and says to verify consistency before relying on it.
  `gt_manifest.json` is the already-reconciled executions summary, so
  every evaluation script (`evaluate_segmenter.py`, `evaluate_labeler.py`)
  reads that instead of re-deriving (and re-risking) the same
  reconciliation from the raw stream. `src/loader.py` originally had a
  `load_gt()` for the raw file that ended up unused everywhere - removed
  it during cleanup rather than leave dead code implying it was load-
  bearing.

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
21 labels, schema-validated. (Both figures shifted slightly on Day 2 after
an off-by-one fix - 152 segments, 17 labels - see below.)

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

## Day 2 — 2026-09-18

**Verification pass.** Re-ran the full pipeline from a clean state and
confirmed `scripts/run_dataset_b.py` reproduces the committed
`segments.jsonl` bit-for-bit. Wrote `scripts/validate_segments.py`
(schema/timestamp/session_id checks) rather than relying on the ad hoc
check I'd done by hand earlier - the earlier check wasn't in the repo,
so it wasn't actually verifiable by anyone else.

Wrote unit tests for the three core modules (`tests/`, stdlib
`unittest`, no new dependency). Testing `labeler.cluster_segments`
directly (not just through the real dataset) surfaced a real crash: a
batch where every segment has route signal but zero free-text signal
crashes `TfidfVectorizer` on an all-empty-string corpus. This case
doesn't occur in Dataset A or B, so it never showed up before - fixed
it anyway (skip the text vectorizer for that batch, rely on the route
feature alone) and re-confirmed `segments.jsonl`'s actual output is
unchanged.

**README re-audit.** Went back through `README.md` and `DATA_SCHEMA.md`
line by line against everything delivered so far, specifically looking
for anything asked for that got missed rather than re-reading my own
report for confirmation bias. Found two real gaps:
- The Step 2 "different handling patterns" question had only one
  qualitative example (process #1), not the quantified answer across
  all top processes the README's phrasing implies. Fixed: computed an
  app-mix breakdown (browser-only / opens Word / opens Excel / other)
  for all 5 top processes and added the table to the report - this
  also surfaced a real finding I'd have otherwise missed, that #1 is
  meaningfully more heterogeneous (no variant above 34%) than #2-5
  (dominated 73-92% by a single "opens Word" variant), which matters
  for why #1 rather than #2-5 was the safer confirmation-step target.
- `gt.jsonl` vs `gt_manifest.json` and the `text_input_complete`
  avoidance were true in the code from Day 1 but never stated as
  deliberate decisions anywhere - added explicit notes above (Day 1
  section) and in `src/loader.py`'s docstring.

Added `SUBMISSION.md` as a candidate-authored entry point, since
`README.md`/`DATA_SCHEMA.md` are the client's unmodified spec and
shouldn't be edited to add "how to read this repo" content.

**Still open, and out of my hands:** how this actually gets submitted
(remote push vs. zip vs. something the client specified outside this
README) and whether the report needs converting to PDF/Word - both
need the user's input, not something to decide unilaterally.

**Code review pass.** Went back through the codebase looking for real
problems rather than re-reading it for reassurance. Measured two
hypotheses before acting on either, and both turned out wrong: repeated
`datetime` construction in the segmenter looked like an obvious
inefficiency but is negligible (0.001s per 2,000 events; JSON parsing
dominates at 0.15s), and I expected segment coverage to be alarmingly
low but it's 82% of recorded wall time. Not optimizing either - but the
coverage figure went into the report, since Step 2's duration numbers
are shares of that 82%, not of total recorded time.

What was actually wrong:
- **`scripts/check_combined_signal.py` was broken** - `ImportError`,
  because it imports `runs`/`detect_hub_app`, which I deleted from
  `segmenter.py` when the hub-app approach lost to burst detection. A
  reviewer running the calibration trail would have hit a crash. Fixed
  by making the script self-contained (the helpers live there now, not
  in production code) - it reproduces the original F1 0.510 exactly,
  which confirms the restored helpers match what the experiment
  originally ran.
- **Stale number in `segmenter.py`'s docstring** - it headlined the
  burst method at F1 0.521, its score at an intermediate stage, which
  reads as the current figure. Now states the actual current numbers.
- **Dead code** - `active_app_name()` was used only by its own unit
  test; nothing in the pipeline called it (the labeler does its own
  extraction). Removed, same as `load_gt()` earlier.
- **Off-by-one** - the sentinel boundary was the last event's own
  timestamp, and the segment slice is half-open, so every session's
  final event was silently excluded from every segment. Fixed and
  covered by a test; effect on results was negligible (F1 0.711 ->
  0.710), which is why it survived this long unnoticed.

**Evaluation rigor (the change I think matters most).** The evaluation
only ever measured segment *starts* within a ±3s tolerance. That's a
half-metric: a segment that starts correctly and then runs ten times too
long scored as a clean hit, and the deliverable is start+end intervals,
not starts. Added interval-overlap (IoU) scoring and, separately, three
trivial baselines - because "F1 0.710" is unfalsifiable without
something to compare it against.

I expected this to make the results look worse. It did the opposite:
mean IoU 0.754 with 85.9% of ground-truth executions matched at IoU >=
0.5, against 0.558 / 59.0% for the best baseline (fixed 30s cuts) and
0.442 / 31.0% for "every app_switch is a boundary". So the segmentation
holds up on the stricter measure, and now there's evidence it earns its
complexity rather than just an unanchored number. Worth noting that had
it gone the other way I'd have reported the worse number - a metric you
only trust when it flatters you isn't a metric.

Also added the O(n²) clustering scalability limit to the report's risk
table. It's invisible at this sample size (~100MB at 2,241 segments) but
the client's stated problem is logs piling up untouched, so their real
corpus is where it breaks - the kind of thing that's cheap to flag now
and expensive to discover during rollout.

**Spec re-audit against README + DATA_SCHEMA.** Went through both files
requirement by requirement. Everything was covered except one thing I'd
been quietly assuming rather than checking, plus one presentation flaw.

**The assumption: "work is not contiguous."** This is the *first*
difficulty the README lists, and I'd never verified my pipeline handles
it. Checked: 9.3% of Dataset A's ground-truth executions carry a
`split_id` (suspended then resumed later), and all 63 sessions contain at
least one - not an edge case. My segmenter doesn't try to stitch the
pieces back together, and on reflection it shouldn't: the deliverable
format is one line per contiguous stretch, so an interrupted process is
correctly represented as two lines *sharing a label*. Which means label
consistency, not boundary placement, is what decides whether interrupted
work is handled - and that's the criterion the spec actually scores.

Measured it (`scripts/evaluate_label_consistency.py`, now a permanent
script rather than the throwaway I first wrote): of 55 multi-piece splits,
87.3% had every piece land on the same label. Good, not perfect, and the
~13% failure mode is stated in the report rather than smoothed over. The
real lesson is that I'd built something that handled this case adequately
by accident and had no evidence either way until I looked - if it had
been 30% I'd have shipped it without knowing.

**Sizing the opportunity properly - the most uncomfortable finding.**
Reading the finished report back, Section 4 hedged: it said the impact
wasn't quantifiable because the test environment's timings are
compressed. True as far as it goes, but it was also avoiding a question
I hadn't actually asked - *how big is the slice we automated?*

Measured it (`scripts/measure_automation_opportunity.py`): the note-entry
+ submit step is **5.8%** of attributed time (8.4 min, 184 confirmations,
2.8s each). Then measured where time actually goes by application, and
Word document work is **20.9%** - **3.6x larger than the thing I built a
tool for**, and I'd already seen the signal for it in my own variant
table (73-92% of processes #2-5 open Word) and moved past it.

So the honest position: the target is defensible but it isn't the
biggest one, and the report was presenting a tractability-driven choice
as though it were an ROI-driven one. The reason it's still the right
first pick is real - the note step is fully specified by the logs (260
sample strings, 12 templates, working DOM selectors) while the Word work
shows only that Word was open, not what goes in it, so any design for it
today would be guesswork. But that argument has to be *made*, not
implied, and the size gap has to be stated rather than left for a
reviewer to compute and wonder about.

Rewrote Section 4 around the measured numbers, re-ranked the Step 2
candidates to put Word document generation second (biggest opportunity,
blocked only on getting the .docx templates), and added specifiability
as an explicit fourth ranking criterion, since that's what actually
drove the decision. Better to be the one who names the gap than to have
it found.

**The presentation flaw: opaque labels.** Labels were `process_0` ..
`process_16`. The spec permits any naming, so this was compliant, but the
*numbers were assigned by cluster index* - meaning they shifted whenever
the pipeline re-ran (I'd already had to write a caveat about this into
the report). Now derived from each cluster's dominant portal route:
`payroll_items`, `onboarding`, `leave_applications`, `social_insurance`,
`resident_tax`, with the small tail named by dominant app. Readable to a
reviewer opening the file, and verified stable by running the pipeline
twice and diffing. Deleted the caveat - better to remove the failure mode
than document it.
