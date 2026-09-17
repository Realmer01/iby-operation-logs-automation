"""Step 3 prototype: confirmation-note generation engine.

The largest recurring pattern found in Dataset B (see WORKLOG.md / final
report) is a "read visible case fields -> compose a mandated confirmation
sentence -> submit" loop, repeated across almost every business process in
the portal (expense settlement, payroll changes, IT requests, purchase
orders, ...). The sentence is a fixed template per process, not a judgment
call - the human is doing data entry/formatting, not deciding anything.

This engine is deliberately a *shared foundation* (one templating engine +
a per-process template registry in templates.json) rather than one
hardcoded script, per the assignment's framing that scope/generality is
itself part of the ROI question: the marginal cost of adding a new process
here is one JSON entry, not new code.

Safety design: a case is only auto-submitted if
  (a) its process has a registered template,
  (b) auto_submit is true for that process, and
  (c) every required field is actually present on the case.
Anything else is routed to needs_review rather than guessed at - this is
the mechanism by which invoice_reconciliation and budget_variance_analysis
(the two processes found to involve real judgment, not just formatting)
are kept out of auto-submission, and by which a case with unexpected/
missing data degrades safely instead of submitting a wrong note.
"""
import json
import os

TEMPLATES_PATH = os.path.join(os.path.dirname(__file__), "templates.json")


def load_templates(path=TEMPLATES_PATH):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class ProcessingResult:
    def __init__(self, case_id, process, action, note=None, reason=None):
        self.case_id = case_id
        self.process = process
        self.action = action  # "submit" | "needs_review"
        self.note = note
        self.reason = reason

    def to_dict(self):
        return {
            "case_id": self.case_id,
            "process": self.process,
            "action": self.action,
            "note": self.note,
            "reason": self.reason,
        }


def process_case(case, templates=None):
    """case: dict with at least {"case_id", "process", **fields}.

    Returns a ProcessingResult. Never raises on bad/missing data - a case
    that can't be safely auto-processed is routed to needs_review with a
    reason, which is the point: this function is the boundary past which
    nothing gets submitted without either a known-safe template match or
    an explicit human sign-off.
    """
    templates = templates or load_templates()
    case_id = case.get("case_id", "<unknown>")
    process = case.get("process")

    tmpl = templates.get(process)
    if tmpl is None:
        return ProcessingResult(case_id, process, "needs_review",
                                 reason=f"unrecognized process '{process}'")

    if tmpl["template"] is None:
        return ProcessingResult(case_id, process, "needs_review",
                                 reason="process excluded from automation scope (see templates.json notes)")

    missing = [f for f in tmpl["required_fields"] if f not in case or case[f] in (None, "")]
    if missing:
        return ProcessingResult(case_id, process, "needs_review",
                                 reason=f"missing required field(s): {', '.join(missing)}")

    try:
        note = tmpl["template"].format(**case)
    except (KeyError, IndexError) as exc:
        return ProcessingResult(case_id, process, "needs_review",
                                 reason=f"template formatting failed: {exc}")

    if not tmpl.get("auto_submit"):
        return ProcessingResult(case_id, process, "needs_review", note=note,
                                 reason="process configured as auto_submit=false (see templates.json notes)")

    return ProcessingResult(case_id, process, "submit", note=note)


def process_batch(cases, templates=None):
    templates = templates or load_templates()
    return [process_case(c, templates) for c in cases]
