from django.test import SimpleTestCase

from checklists.services.subcheck_rule_engine import (
    evaluate_automated_subchecks,
    evaluate_one_automated_subcheck,
)


class AutomatedSubCheckRuleEngineTests(SimpleTestCase):
    def scanner_data(self, notices=None, positions=None, aadhaar=False):
        notices = notices if notices is not None else []
        positions = positions or []
        findings = [{"category": "Aadhaar"}] if aadhaar else [{"category": "email"}]
        return {
            "steps": {
                "STEP-01": {
                    "status": "COMPLETED",
                    "result": {
                        "summary": {},
                        "personal_data_summary": {
                            "total_collection_points": len(findings),
                        },
                        "findings": findings,
                    },
                },
                "STEP-02": {
                    "status": "COMPLETED",
                    "result": {
                        "notice_results": [
                            {
                                "name": f"field-{index}",
                                "notice_found": value,
                                "position": (
                                    positions[index]
                                    if index < len(positions)
                                    else ("BEFORE" if value else "NOT_FOUND")
                                ),
                            }
                            for index, value in enumerate(notices)
                        ]
                    },
                },
                "STEP-04": {
                    "status": "COMPLETED",
                    "result": {
                        "step_04": {
                            "forms": [{
                                "evidence": {
                                    "items": [{
                                        "evidence_id": "evidence-1",
                                        "evidence_type": "screenshot",
                                        "capture_status": "CAPTURED",
                                    }]
                                }
                            }]
                        }
                    },
                },
                "STEP-05": {
                    "status": "COMPLETED",
                    "result": {"processing_activities": [{"purpose": "analytics"}]},
                },
                "STEP-07": {
                    "status": "COMPLETED",
                    "result": {"controls": [{"name": "consent-state"}]},
                },
                "STEP-13": {
                    "status": "COMPLETED",
                    "result": {"records": [{"name": "cookie-1", "result": "NEED_REVIEW"}]},
                },
            }
        }

    def test_b5_dynamic_notice_outcomes(self):
        cases = [
            ([True, True, True], "COMPLIANCE"),
            ([False, False, False, False], "NON_COMPLIANCE"),
            ([True, False, True, False, False], "PARTIAL"),
            ([], "NOT_EVALUATED"),
        ]
        for records, expected in cases:
            with self.subTest(records=records):
                result = evaluate_one_automated_subcheck("B5", self.scanner_data(records))
                self.assertEqual(result["status"], expected)

    def test_b22_does_not_treat_ambiguous_timing_as_pass(self):
        data = self.scanner_data([True], ["BEFORE_OR_AT"])
        result = evaluate_one_automated_subcheck("B22", data)
        self.assertEqual(result["status"], "REVIEW")

    def test_b31_only_flags_explicit_aadhaar_identification(self):
        result = evaluate_one_automated_subcheck(
            "B31", self.scanner_data([True], aadhaar=True)
        )
        self.assertEqual(result["status"], "REVIEW")

    def test_all_eleven_rules_are_registered(self):
        results = evaluate_automated_subchecks(self.scanner_data([False, False]))
        self.assertEqual(len(results), 11)
        self.assertEqual(
            {item["checklist_code"] for item in results},
            {"B4", "B5", "B7", "B17", "B22", "B23", "B29", "B30", "B31", "B32", "B34"},
        )
