# Step 3 prototype: confirmation-note generation engine

**Run it:** `python automation/demo_run.py`

## What this is

The largest recurring work pattern found in Dataset B is: open a queued
case, read a few fields already visible on screen, type a fixed-format
confirmation sentence restating those fields into a `#pi-note` textarea,
click `#btn-pi-ok` to submit. This repeats across nearly every process in
the portal (expense settlement, payroll changes, IT requests, purchase
orders, contracts, attendance, onboarding, inventory) - the sentence
differs by process, but the *shape* of the work (read fields -> format
sentence -> submit) is identical everywhere.

- `templates.json` - one entry per business process: its template
  sentence, required fields, the real DOM selectors (where captured),
  and an `auto_submit` flag.
- `note_generator.py` - the engine: given a case (its process + field
  values), looks up the matching template, fills it in, and decides
  submit vs needs_review.
- `demo_run.py` - runs the engine over a sample case queue built from
  real values observed in Dataset B's screen captures, prints the
  outcome per case, writes `demo_run_output.json`.

## What's demonstrated vs what's not

**Demonstrated (runs now, no dependencies beyond the stdlib):** the
template-matching/generation/safety logic - the part that was actually
hard to get right, since it's the part that decides what to say and
whether it's safe to submit unattended.

**Not demonstrated:** driving the actual browser. The real DOM selectors
(`#pi-note`, `#btn-pi-ok`) were captured from Dataset B's `browser_click`/
`browser_form_input` events and are recorded in `templates.json`, so the
connector layer is a known, bounded piece of work (open the case queue
page, click a row, call this engine, write the result into `#pi-note`,
click `#btn-pi-ok` if `action == "submit"`) - but it wasn't built here
because there's no live instance of the client's portal to run it
against, and standing up a fake one and calling that a validated
integration would overstate what's actually proven. See the final report
for how this gap is scoped as follow-up work rather than hidden.

## Safety design

A case is auto-submitted only if its process has a registered template,
that template is marked `auto_submit: true`, AND every required field is
present. Anything else - an unrecognized process, a process deliberately
excluded because it involves real judgment (invoice reconciliation,
budget variance analysis - see `templates.json` notes), a process held
for human sign-off pending a policy threshold (manager-tier expense
approval, purchase orders), or a case with missing data - is routed to
`needs_review` with a stated reason instead of guessed at.
