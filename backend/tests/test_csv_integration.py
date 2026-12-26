from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.agents.account_investigator import investigate_request
from backend.app.agents.eligibility_document_agent import assess_eligibility
from backend.app.core.auth import create_access_token
from backend.app.main import create_app
from backend.app.tools import csv_data_loader, document_tool, payment_calculation_tool
from backend.app.workflows.loan_workflow import LoanWorkflowRunner


class Phase3CSVIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "csv_integration.db"
        self.app = create_app()
        self.app.state.workflow_runner = LoanWorkflowRunner(db_path=self.db_path)
        self.client = TestClient(self.app)
        self.cust1_token = create_access_token("u-cust-1", "customer", customer_id="CUST-001")
        self.cust2_token = create_access_token("u-cust-2", "customer", customer_id="CUST-002")
        self.cust28_token = create_access_token("u-cust-28", "customer", customer_id="CUST-028")
        self.lsa_token = create_access_token("u-lsa-1", "loan_servicing_agent")

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_payment_calculation_tools_use_real_csv_history(self) -> None:
        cmp_res = payment_calculation_tool.compare_payments("LOAN-001", 3, 4, customer_id="CUST-001")
        self.assertEqual(cmp_res["status"], "completed")
        self.assertEqual(cmp_res["comparison"], "increased")
        self.assertEqual(cmp_res["difference"], 328.41)

        ana_res = payment_calculation_tool.analyze_payment_change("LOAN-001", customer_id="CUST-001")
        self.assertEqual(ana_res["status"], "completed")
        self.assertEqual(ana_res["cause"], "Interest rate revision during loan term")
        self.assertTrue(ana_res["evidence_available"])
        self.assertEqual(ana_res["deterministic_emi"], 8791.59)

        # Missing history loan returns honest insufficient_data
        missing_ana = payment_calculation_tool.analyze_payment_change("LOAN-030")
        self.assertEqual(missing_ana["status"], "insufficient_data")

    def test_document_tools_check_and_verify_real_csv_submissions(self) -> None:
        doc_ok = document_tool.check_document_status("DOC-0001")
        self.assertTrue(doc_ok["found"])
        self.assertEqual(doc_ok["status"], "verified")
        self.assertTrue(doc_ok["verified"])

        doc_missing = document_tool.check_document_status("DOC-9999")
        self.assertFalse(doc_missing["found"])
        self.assertEqual(doc_missing["status"], "not_found")

        ver_c1 = document_tool.verify_submission("CUST-001", loan_id="LOAN-001")
        self.assertTrue(ver_c1["records_available"])
        self.assertIn("Customer ID proof", ver_c1["verified"])

        checklist_self_emp = document_tool.generate_document_checklist(
            "documents_needed", employment_type="self_employed", is_secured=False
        )
        salary_row = next(item for item in checklist_self_emp if item["category"] == "Latest 3 months salary slips")
        self.assertFalse(salary_row["required"])

    def test_cross_customer_isolation_and_incomplete_records(self) -> None:
        res_iso = investigate_request("loan_modification", "CUST-001", "LOAN-003")
        self.assertIsNone(res_iso["loan_details"])
        self.assertEqual(res_iso["payment_history"], [])

        # CUST-002 / LOAN-003 has dti_ratio=56.0 (>50%) -> ineligible
        elig_dti = assess_eligibility("loan_modification", "CUST-002", "LOAN-003")
        self.assertEqual(elig_dti["eligibility_status"], "ineligible")
        self.assertTrue(any(c["rule"] == "dti_ratio" for c in elig_dti["unmet_conditions"]))

        # CUST-028 has 0 loans -> cannot_determine
        elig_no_loan = assess_eligibility("loan_modification", "CUST-028")
        self.assertEqual(elig_no_loan["eligibility_status"], "cannot_determine")

    def test_customer_overview_endpoint_and_all_five_csv_workflows(self) -> None:
        # Customer 1 can inspect own overview, blocked from Customer 2
        ov1 = self.client.get(
            "/api/v1/customers/CUST-001/overview",
            headers={"Authorization": f"Bearer {self.cust1_token}"},
        )
        self.assertEqual(ov1.status_code, 200, ov1.text)
        data1 = ov1.json()
        self.assertEqual(data1["customer"]["full_name"], "Aarav Sharma")
        self.assertEqual(len(data1["loans"]), 2)
        self.assertEqual(data1["loans"][0]["calculated_emi"], 8791.59)

        ov_forbidden = self.client.get(
            "/api/v1/customers/CUST-002/overview",
            headers={"Authorization": f"Bearer {self.cust1_token}"},
        )
        self.assertEqual(ov_forbidden.status_code, 403)

        ov_not_found = self.client.get(
            "/api/v1/customers/CUST-999/overview",
            headers={"Authorization": f"Bearer {self.lsa_token}"},
        )
        self.assertEqual(ov_not_found.status_code, 404)

        # Submit all 5 request types for CUST-001 / LOAN-001
        scenarios = [
            ("payment_change", {"loan_id": "LOAN-001"}, "eligible"),
            ("payment_deferral", {"loan_id": "LOAN-001"}, "eligible"),
            (
                "payment_date_change",
                {
                    "loan_id": "LOAN-001",
                    "requested_new_date": "2027-01-12",
                    "request_date": "2026-12-10",
                },
                "eligible",
            ),
            ("loan_modification", {"loan_id": "LOAN-001"}, "eligible"),
            ("documents_needed", {"loan_id": "LOAN-001"}, "cannot_determine"),
        ]
        for rt, ctx, expected_elig in scenarios:
            resp = self.client.post(
                "/api/v1/requests",
                headers={"Authorization": f"Bearer {self.cust1_token}"},
                json={"customer_id": "CUST-001", "request_type": rt, "context": ctx},
            )
            self.assertEqual(resp.status_code, 201, resp.text)
            body = resp.json()
            self.assertEqual(body["eligibility_status"], expected_elig, f"Failed for {rt}: {body}")
            self.assertEqual(body["customer_profile"]["customer_id"], "CUST-001")
            if rt != "documents_needed":
                self.assertEqual(body["loan_details"]["loan_id"], "LOAN-001")
                self.assertEqual(body["calculation_results"]["integration_status"], "csv_loaded")

        # No-loan customer (CUST-028 has 0 loans) is rejected from submitting servicing requests
        r28 = self.client.post(
            "/api/v1/requests",
            headers={"Authorization": f"Bearer {self.cust28_token}"},
            json={"customer_id": "CUST-028", "request_type": "loan_modification"},
        )
        self.assertEqual(r28.status_code, 400)
        self.assertIn("no eligible loan", r28.json()["detail"].lower())


if __name__ == "__main__":
    unittest.main()
