import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "automation"))
from note_generator import process_case, load_templates  # noqa: E402


class TestNoteGenerator(unittest.TestCase):
    def setUp(self):
        self.templates = load_templates()

    def test_valid_expense_case_auto_submits(self):
        case = {"case_id": "T1", "process": "expense_settlement",
                "category": "交通費精算", "amount_yen": "1,000"}
        result = process_case(case, self.templates)
        self.assertEqual(result.action, "submit")
        self.assertIn("交通費精算", result.note)
        self.assertIn("1,000円", result.note)

    def test_missing_required_field_needs_review(self):
        case = {"case_id": "T2", "process": "expense_settlement", "category": "研修費"}
        result = process_case(case, self.templates)
        self.assertEqual(result.action, "needs_review")
        self.assertIn("amount_yen", result.reason)

    def test_excluded_process_never_submits(self):
        case = {"case_id": "T3", "process": "invoice_reconciliation", "amount_yen": "500"}
        result = process_case(case, self.templates)
        self.assertEqual(result.action, "needs_review")

    def test_unrecognized_process_needs_review(self):
        case = {"case_id": "T4", "process": "not_a_real_process"}
        result = process_case(case, self.templates)
        self.assertEqual(result.action, "needs_review")
        self.assertIn("unrecognized", result.reason)

    def test_auto_submit_false_process_generates_note_but_holds(self):
        case = {"case_id": "T5", "process": "expense_approval_manager",
                "category": "接待交際費", "amount_yen": "129,596"}
        result = process_case(case, self.templates)
        self.assertEqual(result.action, "needs_review")
        self.assertIsNotNone(result.note)  # note text is still generated, just held

    def test_all_templates_load_without_error(self):
        self.assertGreaterEqual(len(self.templates), 10)


if __name__ == "__main__":
    unittest.main()
