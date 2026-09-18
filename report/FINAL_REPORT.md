# Final Report — Operation Logs to Automation Proposal

Submitted with 2 days available against the nominal 7-day window (see
"Time allocation" at the end for why, and `WORKLOG.md` for the day-by-day
account this report summarizes).

---

## 1. Step 1 summary (detail in WORKLOG.md)

### Approaches considered before building

Three options were compared before writing segmentation code, since
picking wrong is expensive to unwind on a 2-day budget:

1. **Rule-based heuristics + clustering** - no dependencies, fully
   deterministic and reproducible, fast to iterate and easy to defend.
   Ceiling limited by whatever signal can be found by hand.
2. **A supervised model trained on Dataset A** - could in principle push
   boundary accuracy higher, but its main strength doesn't transfer:
   the README states Dataset B is different departments, processes and
   applications, so a *labeller* trained on A's process identities is
   worthless on B. Only a generic boundary detector would carry over,
   for substantially more work and a real risk of fitting A's synthetic
   generation quirks rather than real structure.
3. **LLM-assisted segmentation/labeling** - the strongest option for
   handling Japanese process semantics and step-to-step variation, but
   it required API access that wasn't available for this engagement,
   and would have added cost, latency, non-determinism and an external
   failure mode to debug under deadline.

**Chose (1).** (2) was rejected on transfer grounds more than effort;
(3) was rejected on availability, with the fallback plan of using an LLM
only for the labeling step if the rule-based approach proved clearly
insufficient - it didn't, so that was never needed.

### Result

Segmentation ended up rule-based (idle-gap and hub-app signals both tested
and rejected in favor of app_switch-burst detection + browser navigation
events), calibrated against Dataset A's 1,752 ground-truth executions.
Measured three ways, because a single number here is easy to mislead with:

| Strategy | Start-boundary F1 | Mean IoU | Matched at IoU ≥ 0.5 |
|---|---|---|---|
| **This segmenter** | **0.710** (P 0.63 / R 0.81) | **0.754** | **85.9%** |
| Baseline: fixed 30s cuts | 0.146 | 0.558 | 59.0% |
| Baseline: fixed 60s cuts | 0.104 | 0.454 | 32.5% |
| Baseline: every `app_switch` is a boundary | 0.015 | 0.442 | 31.0% |

Two things worth being explicit about. First, **start-boundary F1 only
scores where segments begin** - a segment that starts correctly then runs
far too long still counts as a hit - so the interval-overlap (IoU) column
is the more honest measure of whether recovered units of work actually
line up with real ones, and it's reported alongside rather than instead
of F1. Second, **the baselines exist because 0.710 is meaningless in
isolation**; they show the approach is decisively better than trivial
strategies (4.9x the F1 and +0.20 mean IoU over the best baseline) rather
than asking the reader to take the number on faith.

Labeling uses TF-IDF over window-title/extracted-text tokens plus a
separately-weighted portal URL-route signal, clustered with agglomerative
clustering: **process_purity ≈ 0.70** on Dataset A's 15 true codes, and
**88% cluster-route-purity** on Dataset B's recoverable URL-route proxy.

**Interrupted work.** The README names "work is not contiguous" as the
first difficulty of Step 1, and it is not a rare edge case here: **9.3% of
Dataset A's ground-truth executions carry a `split_id`** (the person
suspended the process and resumed it later), and **every one of the 63
sessions contains at least one**. The segmenter deliberately does *not*
try to stitch the pieces back into one span - each contiguous stretch is
emitted as its own segment, which is what the deliverable format expects
(one line per stretch, with the same label reused). That makes *label
consistency*, not boundary placement, the thing that determines whether
interrupted work is handled correctly. Measured directly
(`scripts/evaluate_label_consistency.py`): of the 55 multi-piece splits
resolvable to segments, **87.3% had every piece receive the same label**.
The remaining ~13% are cases where a resumed stretch looked different
enough on screen to land in a different cluster - a real and stated
limitation, not a solved problem.

Segments cover **145.5 of 176.2 recorded minutes (83%)** across Dataset B;
the remaining 17% is time that fell into no segment at all - short
fragments below the 8-second minimum, and genuine gaps between pieces of
work. That residual is expected (the README notes unrelated operations
are mixed into the stream) but is stated here rather than left implicit,
since every Step 2 duration figure below is a share of the 83%, not of
total recorded time.

These numbers are reported as-is, not cherry-picked from a longer sweep -
the README explicitly frames "good enough" as a judgment call, not a
hidden threshold, and un-picked thresholds are noted in `WORKLOG.md`.
`segments.jsonl` (152 segments, 17 labels, all 15 Dataset B sessions) is
the Step 1 deliverable.

---

## 2. Step 2 — Analysis of Dataset B

### What's actually in the data

Dataset B is HR/Finance/Logistics back-office work performed by **4
distinct staff members** (inferred from the 4 distinct machine IDs across
15 recording sessions - `CHAITANYA0BCF`, `LAPTOP-76QMG9DE`, `NEELA9BAF`,
`SIDDHIGUPTAB00B`) against a shared internal portal (`受発注在庫管理シ
ステム` / order-inventory, `HR人事給与システム` / HR-payroll,
`財務会計システム` / finance-accounting - three system "skins" on what's
functionally one shared portal architecture, reached through the same
browser).

The segmenter recovered 152 segments totaling ~145 minutes of logged
activity, clustering into a handful of genuinely distinct, recurring
processes plus a long tail of small/rare clusters. The top 5 by total
time, all touching **all 4 staff members**:

| # | Process (Japanese name on screen) | Label in `segments.jsonl` | Executions | Sessions | Total time | Avg/exec |
|---|---|---|---|---|---|---|
| 1 | Expense settlement / payroll change (経費精算・給与変更) | `payroll_items` | 38 | 13/15 | 50.9 min | 80s |
| 2 | New-hire onboarding (入社手続き) | `onboarding` | 24 | 9/15 | 25.2 min | 63s |
| 3 | Attendance / leave requests (勤怠・休暇申請) | `leave_applications` | 29 | 10/15 | 21.0 min | 43s |
| 4 | Benefits applications (福利厚生申請) | `social_insurance` | 17 | 6/15 | 17.2 min | 61s |
| 5 | Resident tax processing (住民税・その他) | `resident_tax` | 15 | 7/15 | 14.5 min | 58s |

(One further cluster - `dashboard`, 15 segments spread across 13 of 15
sessions but averaging only 16s each - is almost certainly navigation
between tasks rather than a process in its own right, and is excluded
from the ranking. The remaining long tail is 11 small clusters of 1-2
segments each, labelled by their dominant application rather than a
portal route.)

Labels in `segments.jsonl` are named from each cluster's own dominant
portal route (`payroll_items`, `onboarding`, `leave_applications`,
`social_insurance`, `resident_tax`) rather than by cluster index, so the
same process keeps the same label across re-runs - verified by running
the pipeline twice and diffing the output.

### What each process actually consists of

Reading the captured `browser_click`/`browser_form_input`/`extracted_text`
events down to individual actions (not just aggregate stats) showed
something more specific and more useful than "these are the biggest
buckets": **nearly every one of these processes, and several smaller
ones, follow the identical shape** - open a queued case, read 2-4 fields
already visible on screen, type a rigid-format confirmation sentence
restating those fields into a `#pi-note` textarea, click `#btn-pi-ok`.
Pulling ~260 distinct confirmation-note strings out of Dataset B's
`extracted_text` surfaced **12 distinct template families** across
expense settlement, payroll changes, IT requests, purchase orders,
contracts, attendance, onboarding, benefits, and inventory adjustment -
e.g.:

```
経費精算確認済み。費目：交通費精算　金額：6,066円。規程内であることを確認した。
給与変更登録。変更種別：扶養控除変更。適用日：2026-07-02。確認完了。
IT申請処理完了。申請種別：ICカード再発行申請。申請者：島田 奈々。情報システム部へ転送済み。
```

Two families stood out as **not** fitting this shape - `請求書照合`
(invoice reconciliation) branches on whether an amount discrepancy
exists ("差異あり要確認" vs "差異なし承認"), and `予算差異分析`
(budget variance analysis) references a "corrective action policy" that
isn't just restating visible numbers. Both involve real judgment the
logs don't give enough information to encode safely, and are treated as
out of scope below.

### Variant check

For each of the top 5 processes, classified every execution by which
desktop app (beyond the browser) it touched, if any:

| Process | Browser-only | Opens Word | Opens Excel | Other (Notepad/Explorer/...) |
|---|---|---|---|---|
| #1 Expense settlement / payroll change (n=38) | 18% | 34% | 18% | 29% |
| #2 Onboarding (n=24) | 0% | 92% | 8% | 0% |
| #3 Attendance / leave requests (n=29) | 7% | 86% | 3% | 3% |
| #4 Benefits applications (n=17) | 0% | 82% | 6% | 12% |
| #5 Resident tax processing (n=15) | 20% | 73% | 0% | 7% |

This confirms the README's framing that the same process doesn't always
follow the same steps, but shows it's not uniform across processes: #1
is the most heterogeneous (its executions split across all four buckets,
no single pattern above 34%), while #2-5 are dominated by a single
variant (opening a Word document - a checklist or notice template)
occurring in 73-92% of cases. That skew matters for scoping: #1's
variety is part of why its confirmation-note step (constant across all
four buckets - the branching is in *what precedes it*, not the
confirmation itself) was the safer automation target, while #2-5's
Word-heavy majority variant is a natural second-wave candidate once a
document-templating capability exists (not built here - see Step 3
scope).

### Prioritized automation candidates

Ranked by (a) time consumed, (b) how many of the 4 staff it affects,
(c) confirmed absence of real judgment (from reading actual note text,
not assumed), and critically (d) **whether the logs contain enough to
specify it correctly** - an opportunity that can't be specified can't be
built, however large it looks.

That fourth criterion changes the order, so it's worth being explicit:
the single largest automatable-looking block is *not* ranked first.

1. **Expense settlement / payroll change confirmation** - the routine
   sub-flow shows zero branching across every instance observed, and is
   fully specified by the logs (12 exact templates from 260 real note
   strings, plus working DOM selectors). Worth **5.8%** of attributed
   time - modest, but buildable today with no external dependency.
   **Chosen for Step 3, on specifiability rather than size.**
2. **Word document generation for onboarding / leave / benefits** -
   **20.9%** of attributed time, 3.6x candidate #1, and the biggest
   single opportunity in the data. Ranked second only because the logs
   show Word being *used* without showing the templates or field
   mappings, so it cannot be specified from this evidence alone. Blocked
   on one thing: obtaining the .docx templates plus a worked example per
   process. **This should be the next thing built**, and it extends the
   same template-registry design rather than replacing it.
3. **IT request forwarding** - small in time, but unambiguously
   judgment-free (always forwards to IT, no branching at all) and its
   template was already fully characterized in Step 2. The cheapest
   possible addition to the existing engine.
4. **Onboarding / attendance / benefits confirmations** (the note step,
   distinct from #2's document step) - same read-fields-format-sentence
   shape, but each asserts a claim (checklist completed, leave balance
   checked) not independently verifiable from the logs. See the
   `templates.json` notes for the specific blocking field on each.
5. **Invoice reconciliation / budget variance analysis** - explicitly
   **not** recommended for automation on the evidence available; both
   involve a real decision the logs show being made differently case to
   case, and nothing in scope here can distinguish "difference exists"
   from "no difference" without the underlying source-of-truth numbers,
   which weren't captured in the log stream.

---

## 3. Step 3 — What was built

### Why this process, and why this scope

Built the **confirmation-note generation engine** (`automation/`):
a small templating engine (`note_generator.py`) driven by a per-process
template registry (`templates.json`), covering candidate #1 fully (both
its routine and manager-escalation sub-flows) and defining
(but not yet DOM-wiring) 7 more processes discovered to share the same
shape during Step 2, so extending coverage later is a JSON edit, not new
code. The two processes found to involve real judgment (invoice
reconciliation, budget variance analysis) are explicitly excluded rather
than covered with a guessed decision rule.

This is a deliberately narrow scope relative to what was *discovered*
(12 template families total) versus what was *fully wired to real DOM
selectors* (3: `expense_settlement`, `expense_approval_manager`,
`payroll_change`, all sharing the same `#pi-note`/`#btn-pi-ok` selectors
captured from real `browser_click` events - together, "process #1")
versus what actually **auto-submits** (2 of those 3 - the manager-
escalation sub-flow generates a correct note but is held for review, see
below). The remaining 7 automatable families (everything except the 2
excluded for real judgment) have templates defined but no captured DOM
selectors, so extending coverage there is scoped but not demoed. That
gap is intentional: a broadly applicable design has a higher ceiling,
but delivers zero value if it isn't finished, and 2 days doesn't allow
validating 12 field schemas against real system behavior. The report
treats "defined in `templates.json` but not demoed" as exactly that -
not silently claimed as done.

### Why this implementation form (and what was rejected)

- **Rejected: LLM agent.** No LLM API access was available for this
  engagement, and more importantly the actual task here needs zero
  judgment - it's 1:1 field substitution into a fixed sentence. An LLM adds latency, cost, and a new failure mode (an
  occasionally-wrong paraphrase) to a job that a plain `str.format()`
  does perfectly and deterministically. Reaching for an LLM here would
  be solving a problem that doesn't exist at the expense of one that
  does (reliability).
- **Rejected: full browser-driving RPA (Playwright/Selenium) as the
  demoed artifact.** Attempted this - the CSS selectors captured from
  real events (`#pi-note`, `#btn-pi-ok`) made it look feasible - but
  there's no live instance of the client's portal available in this
  engagement to drive, and the dev machine's disk filled up mid-install
  (`ENOSPC` on the browser binary download, a real, logged failure - see
  `WORKLOG.md`) before that could even be tested against a mock. Standing
  up a fake portal and calling that a validated integration would
  overstate what's actually proven; the selectors are recorded in
  `templates.json` so the connector work is scoped and ready, but it's
  honestly reported as not built, not hidden behind a fake demo.
- **Chosen: a plain Python templating engine.** Zero runtime
  dependencies, deterministic, trivially testable (`demo_run.py` proves
  the matching/generation/safety logic end-to-end against sample data
  drawn from real observed values), and the actual hard part - deciding
  *what's safe to auto-submit* - lives entirely in this layer regardless
  of what eventually drives the browser. Building the safety logic first
  and the browser connector second (rather than the reverse) means the
  riskier, judgment-laden decisions get made and reviewed before any
  code can actually click a real "confirm" button.

---

## 4. What manual work remains, and realistic impact

**Still fully manual after this prototype:**
- The browser-connector layer itself (open the queue, click a row, read
  its fields into the engine's input shape, write the result back,
  click confirm) - not built, per above. This is the largest concrete
  gap between "prototype" and "usable tool."
- 7 of the 12 discovered template families - defined in `templates.json`
  but not DOM-wired or field-validated against the real system (all
  automatable families except the 3 that share process #1's selectors
  and the 2 excluded for real judgment).
- Manager-tier expense approval and the "checklist/document verified"
  claims (onboarding, contract management) - the engine can generate
  correct note *text* for these, but `auto_submit` is deliberately left
  `false` because nothing in the logs proves the underlying check
  (a policy threshold, a document review) actually happened. A human
  still has to do the real verification; the tool only saves them the
  typing.
- Invoice reconciliation and budget variance analysis - excluded
  entirely, remain 100% manual (as they should, on current evidence).

### Realistic impact - measured, including the uncomfortable number

`scripts/measure_automation_opportunity.py` sizes this directly rather
than describing it:

| | Share of all attributed time |
|---|---|
| **Slice this prototype targets** (note entry + submit, `payroll_items`) | **5.8%** — 8.4 min, 184 confirmations, 16.6% of that process |
| Microsoft Word document work | 20.9% — 30.2 min |
| Browser (portal) work overall | 68.5% — 98.9 min |

**The slice we automated is small, and 3.6x smaller than the Word
document work we did not automate.** That deserves stating plainly
rather than hedging, because a reader can compute it from the numbers
above in thirty seconds.

**Why the smaller target was still the right first pick.** The choice was
driven by what the logs can *specify*, not by what looks biggest:

- The confirmation step is **fully characterized**. 260 real note strings
  were extracted, yielding 12 exact templates, with the DOM selectors
  (`#pi-note`, `#btn-pi-ok`) captured from real events. It can be built
  correctly from the logs alone, with no access to the client's systems.
- The Word work is **not characterized at all**. The logs show Word being
  focused for 30 minutes; they do not show the document templates, the
  field mappings, or what is typed where. Automating it would require
  template access nobody has handed over. Any design proposed for it
  today would be guesswork dressed as a plan - exactly the "proposal
  built purely on optimistic assumptions" the assignment warns against.

So the honest framing is: **this is the largest slice that could be
specified safely from the available evidence, not the largest slice that
exists.** Going after the bigger prize is a real recommendation (below),
not an oversight.

**What this is worth in production is deliberately not claimed.** The
2.8s average per confirmation comes from a test environment whose waits
the README states are compressed, so multiplying it out would produce a
confident-looking number built on a known-invalid basis. What *is*
defensible: 184 confirmations occurred in ~145 minutes of recorded work
across 4 people, the step involves zero judgment, and it recurs for
nearly every staff member - so whatever a single confirmation costs in
production, it is paid constantly.

**Recommended next target, with the reason it wasn't this one:** Word
document generation for onboarding/leave/benefits (processes #2-5, where
73-92% of executions open Word). It is 3.6x the time, and the same
template-registry design extends to it directly - `templates.json` would
gain document templates alongside note templates. The single blocker is
access: obtain the actual .docx templates and one worked example per
process, and the work becomes as specifiable as the note step is now.
That is a one-meeting dependency, not a research project.

---

## 5. Implementation and rollout risks

| Risk | Evidence it's real (not speculative) | Mitigation |
|---|---|---|
| **Auto-submitting a case that actually needed judgment** | Confirmed 2 of 12 observed template families involve real branching (invoice discrepancy, budget corrective action) - if a 13th process turns out to have the same issue and isn't caught before its template ships, a wrong note gets submitted unattended. | The engine's default posture is "unregistered or ambiguous -> needs_review", not "unregistered -> best guess." Every new template addition should go through the same audit this report did (pull real note-text samples, check for branching language) before flipping `auto_submit: true`. |
| **DOM selectors drift** | The selectors in `templates.json` (`#pi-note`, `#btn-pi-ok`) were captured from one snapshot of the real system; any front-end update to that portal breaks the connector silently unless it's tested against selector presence, not just "did the click happen." | Not built yet (see Step 3 scope), but the connector should fail closed (routes to needs_review) rather than clicking blind if the expected selector isn't found - this is a build-time requirement, flagged now before that code exists. |
| **Field data reliability** | `DATA_SCHEMA.md` itself flags `text_input_complete` as unreliable, and this prototype leans on `extracted_text`/DOM attributes instead for exactly that reason - but a real connector reading live DOM values has its own failure modes (a field not yet rendered, a stale value) that this log-based analysis can't observe. | The engine already degrades safely on missing/malformed fields (see `demo_run.py`'s `P1-BROKEN-001` case) - the same discipline needs to extend to the connector layer once built: verify a field's value looks well-formed before trusting it, don't submit on a partial read. |
| **No live system to validate against during this engagement** | Confirmed during Step 3 (Playwright install failure, and more fundamentally no server to point it at even if the install had succeeded). | This is the single biggest reason the prototype's scope stops at the templating engine. Recommended next step is a short validation pass *with* the client's actual system before any auto-submit flag goes live, not skipping straight to production. |
| **The Step 1 pipeline won't scale to the client's actual log volume** | Measured, not assumed: the labeler densifies its TF-IDF matrix and uses agglomerative clustering, which is O(n²) in memory. At Dataset A's 2,241 segments that's ~100MB and fine; at roughly 10x that it becomes multiple GB and falls over. The client's own framing is that "the logs have been piling up untouched," so the real corpus is materially larger than the 78k events analyzed here - this approach would hit that wall during a real deployment, not in this evaluation. | Not a blocker for the analysis delivered here (which is a one-off study, not a running service), but if segmentation is productionized the clustering step needs replacing with something streaming/approximate (MiniBatchKMeans, HDBSCAN, or a precomputed sparse distance matrix), not just given a bigger machine. Flagged now because it's invisible at sample scale and expensive to discover late. |
| **Governance / audit trail** | Not evidenced in the logs one way or the other - the portal shows no visible "who approved this" trail beyond the acting user's own session, which is a governance gap independent of automation. | Any rollout should log which submissions were engine-generated vs. human-typed (the existing `note`/`reason` fields in this prototype's output already separate these), so an auditor can distinguish them after the fact. |

---

## 6. Time allocation

This submission was produced in **2 days against the nominal 7-day
window**, so the allocation below is a record of triage under a real
constraint, not a plan executed at leisure. The governing rule was to
stop at "good enough" at each stage rather than optimize, and to spend
the freed time on verifying what was built instead of building more.

**Day 1 — get all three steps standing (~75% of total effort)**

- **~35%: Step 1.** This blocks everything downstream, so it went first.
  Included two real dead ends (idle-gap segmentation, then hub-app
  segmentation, which scored F1 0.055 in practice despite looking strong
  in an isolated check) - both recorded in `WORKLOG.md` rather than
  quietly replaced by the approach that worked.
- **~20%: Step 2.** Went past pure aggregation (frequency/duration
  tables) into reading actual event-level content. That's what turned
  "here are 5 big clusters" into "here is a concrete automation target
  with a known DOM footprint" - the aggregates alone would not have
  justified Step 3's scope decision.
- **~20%: Step 3.** Deliberately scoped down mid-build, dropping the
  browser-driving layer once it was clear it couldn't be validated in
  this environment, rather than shipping an unvalidated integration and
  calling it done.

**Day 2 — verify and harden rather than add (~25%)**

The single most useful decision of the two days was to spend Day 2 not
building anything new. Four passes, each of which found something:

- **Verification pass:** confirmed the pipeline reproduces
  `segments.jsonl` bit-for-bit, added a schema validator and unit tests.
  Writing tests surfaced a latent crash in the labeler that the real
  datasets happen never to trigger.
- **Spec re-audit:** re-read the README line by line looking for missed
  requirements rather than re-reading my own report for reassurance.
  Found that "work is not contiguous" - the *first* difficulty the
  README names - had never been measured, only assumed. It turned out
  to be handled (87.3%), but I had no evidence either way until I looked.
- **Code review pass:** found a committed script that crashed on import,
  a stale accuracy figure in a docstring, dead code, and an off-by-one
  dropping each session's last event.
- **Evaluation rigor:** replaced a start-boundary-only metric with
  interval IoU plus three baselines, because the original number was
  both incomplete and unfalsifiable.
Reporting ran throughout both days rather than as a final block:
`WORKLOG.md` was written alongside the work, not reconstructed from
memory afterwards, which is why its "what didn't work" entries are
specific about failures that a retrospective write-up would have
quietly smoothed over.

**What I would do with a full 7 days**, in priority order: build and
validate the browser connector against a client staging instance (the
one thing standing between this prototype and actual value); DOM-wire
and field-validate the remaining template families; and revisit the
~13% of interrupted executions that currently receive inconsistent
labels. Notably, none of those are "improve the F1 score" - the
segmentation is already well past the point of diminishing returns
relative to what the client can act on.
