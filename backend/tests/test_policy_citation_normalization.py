"""Focused unit tests for read-time policy citation mojibake normalization."""
from __future__ import annotations

import copy
import unittest

from backend.app.api.routes import (
    _normalize_explainability_for_response,
    _normalize_policy_findings_for_response,
)
from backend.app.rag.pdf_loader import normalize_pdf_text


class PolicyCitationNormalizationTests(unittest.TestCase):
    def test_clean_text_is_unchanged(self) -> None:
        clean = "Loan modification requires 12 on-time EMI payments and DTI below 50%."
        self.assertEqual(normalize_pdf_text(clean), clean)

    def test_corrupted_legacy_sequences_are_repaired(self) -> None:
        corrupted = (
            "FICTIONAL DEMONSTRATION POLICY \xe2\x80\x93 CREATED ONLY FOR POC. "
            "Loan must be \xe2\x89\xa5 12 months old and DTI \xe2\x89\u2044 50%. "
            "Note: \xe2\x80\x9cfictional assumption\xe2\x80\x9d \xe2\x80\x94 it\xe2\x80\x99s clear."
        )
        expected = (
            "FICTIONAL DEMONSTRATION POLICY \u2013 CREATED ONLY FOR POC. "
            "Loan must be \u2265 12 months old and DTI \u2264 50%. "
            "Note: \u201cfictional assumption\u201d \u2014 it\u2019s clear."
        )
        self.assertEqual(normalize_pdf_text(corrupted), expected)

    def test_already_normalized_text_is_idempotent(self) -> None:
        already_clean = (
            "FICTIONAL DEMONSTRATION POLICY \u2013 Loan \u2265 12 months, DTI \u2264 50% \u2014 "
            "\u201cverified\u201d."
        )
        once = normalize_pdf_text(already_clean)
        twice = normalize_pdf_text(once)
        self.assertEqual(once, already_clean)
        self.assertEqual(twice, already_clean)

    def test_response_helpers_do_not_mutate_original_state(self) -> None:
        raw_findings = [
            {
                "filename": "loan_modification_policy.pdf",
                "page": 1,
                "text": "POLICY \xe2\x80\x93 Loan must be \xe2\x89\xa5 12 months old.",
            },
            "Raw \xe2\x89\u2044 50% note",
        ]
        raw_explainability = {
            "policy_evidence": [
                {
                    "filename": "loan_modification_policy.pdf",
                    "page": 1,
                    "excerpt": "DTI \xe2\x89\u2044 50% \xe2\x80\x93 fictional assumption",
                    "distance": 0.49,
                }
            ],
            "verified_facts": {"loan_id": "LOAN-001"},
        }
        findings_snapshot = copy.deepcopy(raw_findings)
        exp_snapshot = copy.deepcopy(raw_explainability)

        norm_findings = _normalize_policy_findings_for_response(raw_findings)
        norm_exp = _normalize_explainability_for_response(raw_explainability)

        # Originals must stay untouched (immutable history preserved)
        self.assertEqual(raw_findings, findings_snapshot)
        self.assertEqual(raw_explainability, exp_snapshot)

        # Returned copies must be clean and preserve metadata/other keys
        self.assertEqual(
            norm_findings[0]["text"],
            "POLICY \u2013 Loan must be \u2265 12 months old.",
        )
        self.assertEqual(norm_findings[0]["filename"], "loan_modification_policy.pdf")
        self.assertEqual(norm_findings[1], "Raw \u2264 50% note")
        self.assertEqual(
            norm_exp["policy_evidence"][0]["excerpt"],
            "DTI \u2264 50% \u2013 fictional assumption",
        )
        self.assertEqual(norm_exp["policy_evidence"][0]["distance"], 0.49)
        self.assertEqual(norm_exp["verified_facts"], {"loan_id": "LOAN-001"})

        # Double-pass must be identical
        self.assertEqual(_normalize_policy_findings_for_response(norm_findings), norm_findings)
        self.assertEqual(_normalize_explainability_for_response(norm_exp), norm_exp)

    def test_empty_and_none_inputs_handled_safely(self) -> None:
        self.assertEqual(_normalize_policy_findings_for_response(None), [])
        self.assertEqual(_normalize_policy_findings_for_response([]), [])
        self.assertIsNone(_normalize_explainability_for_response(None))
        self.assertIsNone(_normalize_explainability_for_response({}))


if __name__ == "__main__":
    unittest.main()
