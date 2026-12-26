from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.core.auth import create_access_token
from backend.app.main import create_app
from backend.app.workflows.loan_workflow import LoanWorkflowRunner


class EndToEndAllFiveWorkflowsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "e2e_workflows.db"
        self.app = create_app()
        self.app.state.workflow_runner = LoanWorkflowRunner(db_path=self.db_path)
        self.client = TestClient(self.app)
        self.c1_tok = create_access_token("cust-user-1", "customer", customer_id="CUST-001")
        self.c2_tok = create_access_token("cust-user-2", "customer", customer_id="CUST-002")
        self.c3_tok = create_access_token("cust-user-3", "customer", customer_id="CUST-003")
        self.c4_tok = create_access_token("cust-user-4", "customer", customer_id="CUST-004")
        self.c28_tok = create_access_token("cust-user-28", "customer", customer_id="CUST-028")
        self.lsa_tok = create_access_token("lsa-user-1", "loan_servicing_agent")
        self.rm_tok = create_access_token("rm-user-1", "relationship_manager")

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    @staticmethod
    def _h(tok: str) -> dict:
        return {"Authorization": f"Bearer {tok}"}

    def _complete_hitl_approval(self, req_id: str, decision: str = "approve", feedback: str = "Verified per policy") -> dict:
        detail = self.client.get(f"/api/v1/requests/{req_id}", headers=self._h(self.lsa_tok)).json()
        r_lsa = self.client.post(
            f"/api/v1/requests/{req_id}/review",
            headers=self._h(self.lsa_tok),
            json={"action": "complete_review", "notes": "LSA verified CSV and RAG policy evidence", "expected_version": detail["version"]},
        )
        self.assertEqual(r_lsa.status_code, 200, r_lsa.text)
        lsa_body = r_lsa.json()
        self.assertTrue(lsa_body["lsa_review_completed"])
        self.assertEqual(lsa_body["review_stage"], "pending_rm_decision")

        r_rm = self.client.post(
            f"/api/v1/requests/{req_id}/decision",
            headers=self._h(self.rm_tok),
            json={"decision": decision, "feedback": feedback, "expected_version": lsa_body["version"]},
        )
        self.assertEqual(r_rm.status_code, 200, r_rm.text)
        return r_rm.json()

    def test_e2e_workflow_1_payment_change_and_hitl_approval(self) -> None:
        resp = self.client.post(
            "/api/v1/requests",
            headers=self._h(self.c1_tok),
            json={"customer_id": "CUST-001", "request_type": "payment_change", "context": {"loan_id": "LOAN-001"}},
        )
        self.assertEqual(resp.status_code, 201, resp.text)
        body = resp.json()
        self.assertEqual(body["eligibility_status"], "eligible")
        self.assertEqual(body["calculation_results"]["payment_comparison"]["difference"], 328.41)
        self.assertEqual(body["calculation_results"]["calculated_emi"], 8791.59)
        self.assertTrue(len(body["payment_history"]) >= 4)
        self.assertTrue(any(p["filename"] == "payment_change_explanations.pdf" for p in body["policy_findings"]))

        final = self._complete_hitl_approval(body["request_id"], decision="approve", feedback="Interest rate change evidence verified")
        self.assertEqual(final["status"], "approved")

        audit = self.client.get(f"/api/v1/requests/{body['request_id']}/audit", headers=self._h(self.rm_tok)).json()
        self.assertTrue(len(audit) >= 5)
        notifs = self.client.get(f"/api/v1/requests/{body['request_id']}/notifications", headers=self._h(self.c1_tok)).json()
        self.assertTrue(any(n["status_at_notification"] == "approved" for n in notifs))

    def test_e2e_workflow_2_payment_deferral_and_workflow_3_payment_date_change(self) -> None:
        # Workflow 2: CUST-004 payment_deferral
        r_def = self.client.post(
            "/api/v1/requests",
            headers=self._h(self.c4_tok),
            json={"customer_id": "CUST-004", "request_type": "payment_deferral"},
        )
        self.assertEqual(r_def.status_code, 201, r_def.text)
        def_body = r_def.json()
        self.assertIsNotNone(def_body["loan_id"])
        self.assertTrue(any(p["filename"] == "deferral_policy.pdf" for p in def_body["policy_findings"]))
        final_def = self._complete_hitl_approval(def_body["request_id"], decision="approve", feedback="Eligible deferral confirmed")
        self.assertEqual(final_def["status"], "approved")

        # Workflow 3: payment_date_change fails 15-day gap -> RM rejects
        r_pdc = self.client.post(
            "/api/v1/requests",
            headers=self._h(self.c1_tok),
            json={
                "customer_id": "CUST-001",
                "request_type": "payment_date_change",
                "context": {"loan_id": "LOAN-001", "requested_new_date": "2026-12-30", "request_date": "2026-12-10"},
            },
        )
        self.assertEqual(r_pdc.status_code, 201, r_pdc.text)
        pdc_body = r_pdc.json()
        self.assertEqual(pdc_body["eligibility_status"], "ineligible")
        final_pdc = self._complete_hitl_approval(pdc_body["request_id"], decision="reject", feedback="Requested date is fewer than 15 days after current due date")
        self.assertEqual(final_pdc["status"], "rejected")

    def test_e2e_workflow_4_modification_and_workflow_5_documents_with_clarification(self) -> None:
        # Workflow 4: CUST-003 LOAN-005 (dti_ratio missing) -> cannot_determine
        r_mod = self.client.post(
            "/api/v1/requests",
            headers=self._h(self.c3_tok),
            json={"customer_id": "CUST-003", "request_type": "loan_modification", "context": {"loan_id": "LOAN-005"}},
        )
        self.assertEqual(r_mod.status_code, 201, r_mod.text)
        mod_body = r_mod.json()
        self.assertEqual(mod_body["eligibility_status"], "cannot_determine")

        # LSA asks customer for clarification
        r_clar_req = self.client.post(
            f"/api/v1/requests/{mod_body['request_id']}/review",
            headers=self._h(self.lsa_tok),
            json={
                "action": "clarify",
                "notes": "Missing DTI ratio documentation",
                "clarification_prompt": "Please share updated income details to confirm DTI.",
                "expected_version": mod_body["version"],
            },
        )
        self.assertEqual(r_clar_req.status_code, 200, r_clar_req.text)
        self.assertEqual(r_clar_req.json()["status"], "awaiting_info")

        # Customer responds and workflow resumes cleanly
        r_cust_clar = self.client.post(
            f"/api/v1/requests/{mod_body['request_id']}/clarify",
            headers=self._h(self.c3_tok),
            json={"response": {"customer_response": "Salary increment proof uploaded at branch"}, "expected_version": r_clar_req.json()["version"]},
        )
        self.assertEqual(r_cust_clar.status_code, 200, r_cust_clar.text)
        self.assertEqual(r_cust_clar.json()["status"], "awaiting_approval")

        # Workflow 5: CUST-001 documents_needed checklist + CUST-028 no-loan block + security / RBAC / CAS checks
        r_docs = self.client.post(
            "/api/v1/requests",
            headers=self._h(self.c1_tok),
            json={"customer_id": "CUST-001", "request_type": "documents_needed"},
        )
        self.assertEqual(r_docs.status_code, 201, r_docs.text)
        self.assertEqual(len(r_docs.json()["document_checklist"]["required_docs"]), 9)

        # CUST-028 (no linked loan) cannot submit servicing requests or access CUST-001's loans
        r_c28_block = self.client.post(
            "/api/v1/requests",
            headers=self._h(self.c28_tok),
            json={"customer_id": "CUST-028", "request_type": "documents_needed"},
        )
        self.assertEqual(r_c28_block.status_code, 400)
        self.assertEqual(
            self.client.get("/api/v1/customers/CUST-001/overview", headers=self._h(self.c28_tok)).status_code,
            403,
        )

        # RBAC: Customer cannot view employee queue or another customer's request
        self.assertEqual(self.client.get("/api/v1/employee/queue", headers=self._h(self.c1_tok)).status_code, 403)
        self.assertEqual(
            self.client.get(f"/api/v1/requests/{mod_body['request_id']}", headers=self._h(self.c1_tok)).status_code,
            403,
        )
        # RBAC: LSA cannot issue RM final decision
        self.assertEqual(
            self.client.post(
                f"/api/v1/requests/{mod_body['request_id']}/decision",
                headers=self._h(self.lsa_tok),
                json={"decision": "approve", "feedback": "Forbidden"},
            ).status_code,
            403,
        )
        # RBAC: RM cannot bypass mandatory LSA review
        self.assertEqual(
            self.client.post(
                f"/api/v1/requests/{mod_body['request_id']}/decision",
                headers=self._h(self.rm_tok),
                json={"decision": "approve", "feedback": "Bypass attempt"},
            ).status_code,
            409,
        )


if __name__ == "__main__":
    unittest.main()
