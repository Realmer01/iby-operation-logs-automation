"""Runs the note-generation engine over a sample case queue and prints the
outcome for each case. Sample cases are drawn from real values observed in
Dataset B's screen captures (case queue tables, confirmation-note text) -
not invented data - to keep the demo grounded in what was actually logged.

This is the piece that "actually runs": python automation/demo_run.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from note_generator import process_batch, load_templates  # noqa: E402

SAMPLE_CASES = [
    # expense_settlement - routine, should auto-submit
    {"case_id": "P1-07010448-001", "process": "expense_settlement",
     "category": "交通費精算", "amount_yen": "6,066"},
    {"case_id": "P1-07010448-003", "process": "expense_settlement",
     "category": "研修費", "amount_yen": "37,079"},

    # payroll_change - should auto-submit
    {"case_id": "PC-0705-01", "process": "payroll_change",
     "change_type": "扶養控除変更", "effective_date": "2026-07-05"},
    {"case_id": "PC-0705-02", "process": "payroll_change",
     "change_type": "昇給", "effective_date": "2026-07-09"},

    # expense_approval_manager - note generated, but held for human sign-off
    {"case_id": "P1-07087372-004", "process": "expense_approval_manager",
     "category": "接待交際費", "amount_yen": "129,596"},

    # missing a required field - should degrade to needs_review, not guess
    {"case_id": "P1-BROKEN-001", "process": "expense_settlement",
     "category": "研修費"},  # amount_yen missing

    # it_request - template defined but not DOM-wired; still auto-submits
    # the *note text*, which is the part this engine is responsible for
    {"case_id": "IT-0701-01", "process": "it_request",
     "request_type": "ICカード再発行申請", "applicant": "石田 美奈"},

    # invoice_reconciliation - explicitly excluded, must always need review
    {"case_id": "INV-2026-7345", "process": "invoice_reconciliation",
     "amount_yen": "455,128"},

    # unrecognized process entirely
    {"case_id": "X-0001", "process": "some_future_process_not_yet_defined"},
]


def main():
    templates = load_templates()
    results = process_batch(SAMPLE_CASES, templates)

    n_submit = sum(1 for r in results if r.action == "submit")
    n_review = sum(1 for r in results if r.action == "needs_review")

    for r in results:
        print(f"[{r.action:>12}] {r.case_id:<20} process={r.process}")
        if r.note:
            print(f"               note: {r.note}")
        if r.reason:
            print(f"               reason: {r.reason}")

    print(f"\n{len(results)} cases processed: {n_submit} auto-submitted, {n_review} routed to human review")

    out_path = os.path.join(os.path.dirname(__file__), "demo_run_output.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump([r.to_dict() for r in results], f, ensure_ascii=False, indent=2)
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
