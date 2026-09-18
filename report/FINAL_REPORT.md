# Final Report — Operation Logs to Automation Proposal

Submitted with 2 days available against the nominal 7-day window (see
"Time allocation" at the end for why, and `WORKLOG.md` for the day-by-day
account this report summarizes).

---

## 1. Step 1 summary (detail in WORKLOG.md)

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

Ranked by (a) total time consumed, (b) how many of the 4 staff it
affects, (c) confirmed absence of real judgment (from reading actual
note text, not assumed):

1. **Expense settlement / payroll change confirmation** - largest by
   time (35% of all logged time), touches every staff member, and the
   confirmation step for the routine sub-flow (`expense_settlement`,
   `payroll_change`) shows zero branching across every instance observed.
   **Highest-priority target - this is what Step 3 builds.**
2. **IT request forwarding** - smaller in total time than the top 5
   above, but included here because it's unambiguously judgment-free
   (always forwards to IT dept, no branching observed at all) and its
   template was already fully characterized during Step 2 - cheapest
   next addition to the same engine.
3. **Onboarding / attendance / benefits confirmations** - same
   read-fields-format-sentence shape, but each references a claim
   (checklist completed, leave balance checked) that isn't independently
   verifiable from the logs alone - see the templates.json notes for
   exactly which fields are the blocker on each. Second-wave candidates,
   pending that verification being available.
4. **Invoice reconciliation / budget variance analysis** - explicitly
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
template registry (`templates.json`), covering the #1-ranked process
fully (both its routine and manager-escalation sub-flows) and defining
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

- **Rejected: LLM agent.** No confirmed API access for this engagement
  (see `IMPLEMENTATION_PLAN.md`), and more importantly the actual task
  here needs zero judgment - it's 1:1 field substitution into a fixed
  sentence. An LLM adds latency, cost, and a new failure mode (an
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

**Realistic impact, if the connector layer were built:** the two
demoed processes alone account for ~51 of the ~145 minutes of logged
activity (35%), recurring 38 times across 13 of 15 sessions - i.e. this
is work nearly every staff member does, repeatedly, not a narrow
specialist task. Automating the confirm-step doesn't eliminate the
underlying case review (a person still needs to decide the case is
legitimate before it reaches this step in most real deployments), but it
removes the mechanical "retype what's already on screen into a sentence"
tail of each case - the part with the least judgment and the most
repetition. Given the test environment's compressed wait times (per the
README, real production timing will differ), this report doesn't claim
a specific time-savings percentage; the defensible claim is *which*
sliver of the work is safe to remove first, not *how much* it's worth
in production minutes.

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

Given 2 days instead of 7, prioritized in this order and stopped once
"good enough" was reached at each stage rather than optimizing further:

- **~40% (Day 1 morning-early afternoon): Step 1.** This blocks
  everything downstream, so it went first. Included two real dead ends
  (idle-gap segmentation, hub-app-only segmentation) that are reported
  honestly in `WORKLOG.md` rather than only showing the approach that
  worked - a 2-day budget doesn't allow re-deriving these later if asked,
  so they're recorded now.
- **~25% (Day 1 late afternoon): Step 2.** Went past pure aggregation
  (frequency/duration tables) into reading actual event-level content,
  because that's what turned "here are 5 big clusters" into "here is a
  concrete, evidenced automation target with a known DOM footprint" -
  the aggregation alone wouldn't have been enough to justify Step 3's
  scope decision.
- **~20% (Day 1 evening): Step 3.** Deliberately scoped down mid-build
  (dropped the browser-driving layer) when it became clear that layer
  couldn't be validated in the time/environment available, rather than
  shipping an unvalidated integration and calling it done.
- **~15% (remaining): this report + WORKLOG.md finalization.** Written
  incrementally alongside the work (WORKLOG.md) rather than
  reconstructed from memory at the end, so the "what didn't work"
  sections are accurate rather than retrospectively cleaned up.
