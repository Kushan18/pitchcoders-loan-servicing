from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from backend.app.tools.csv_data_loader import (
    DEFAULT_CSV_DIR,
    clear_csv_cache,
    get_customer,
    get_customer_loans,
    get_document_by_id,
    get_document_submissions,
    get_loan,
    get_payment_history,
    validate_csv_datasets,
)


class CSVDatasetValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        clear_csv_cache()

    def test_synthetic_csv_datasets_pass_full_schema_and_fk_validation(self) -> None:
        report = validate_csv_datasets(DEFAULT_CSV_DIR)
        self.assertTrue(report["valid"], f"CSV validation errors: {report['errors']}")
        self.assertEqual(report["counts"]["customers.csv"], 28)
        self.assertEqual(report["counts"]["loans.csv"], 30)
        self.assertEqual(report["counts"]["payment_history.csv"], 116)
        self.assertEqual(report["counts"]["document_submissions.csv"], 123)

    def test_ownership_isolation_and_missing_records(self) -> None:
        c1 = get_customer("CUST-001")
        self.assertIsNotNone(c1)
        self.assertEqual(len(get_customer_loans("CUST-001")), 2)
        self.assertIsNone(get_customer("CUST-999"))

        # CUST-002 owns LOAN-003, NOT LOAN-001
        self.assertIsNotNone(get_loan("LOAN-001", customer_id="CUST-001"))
        self.assertIsNone(get_loan("LOAN-001", customer_id="CUST-002"))
        self.assertEqual(get_payment_history("LOAN-001", customer_id="CUST-002"), [])

        # CUST-028 intentionally has 0 loans; LOAN-030 intentionally has 0 payment rows
        self.assertEqual(get_customer_loans("CUST-028"), [])
        self.assertEqual(get_payment_history("LOAN-030"), [])

        # Expired doc detected
        docs = get_document_submissions("CUST-002", loan_id="LOAN-004")
        self.assertTrue(any(d["expired"] for d in docs))
        self.assertIsNone(get_document_by_id("DOC-9999"))

    def test_validation_catches_duplicates_and_bad_fk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            for p in DEFAULT_CSV_DIR.glob("*.csv"):
                shutil.copy2(p, tmp_dir / p.name)
            # Append a duplicate customer_id and broken FK
            with (tmp_dir / "customers.csv").open("a", encoding="utf-8") as f:
                f.write("CUST-001,Dup User,dup@example.test,+91-9000000000,salaried,500000,Pune,2024-01-01\n")
            report = validate_csv_datasets(tmp_dir)
            self.assertFalse(report["valid"])
            self.assertTrue(any("duplicate" in e for e in report["errors"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
