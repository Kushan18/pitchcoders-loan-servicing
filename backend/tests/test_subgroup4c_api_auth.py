from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app.core.auth import create_access_token
from backend.app.main import create_app
from backend.app.workflows.loan_workflow import LoanWorkflowRunner


class Subgroup4CAPIAuthTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "api_4c.db"
        self.app = create_app()
        self.app.state.workflow_runner = LoanWorkflowRunner(db_path=self.db_path)
        self.client = TestClient(self.app)

        self.cust_a_token = create_access_token("user-cust-a", "customer", customer_id="CUST-A")
        self.cust_b_token = create_access_token("user-cust-b", "customer", customer_id="CUST-B")
        self.lsa_token = create_access_token("lsa-01", "loan_servicing_agent")
        self.rm_token = create_access_token("rm-01", "relationship_manager")

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    @staticmethod
    def _auth(token: str) -> dict:
        return {"Authorization": f"Bearer {token}"}

    def test_health_endpoint_reports_ready(self) -> None:
        r = self.client.get("/api/v1/health")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["status"], "ok")
        self.assertTrue(body["rag_ready"])
        self.assertEqual(body["rag_chunks"], 7)

    def test_authentication_expiry_tamper_and_prod_dev_token_rejection(self) -> None:
        # Missing token -> 401
        self.assertEqual(self.client.get("/api/v1/requests").status_code, 401)
        # Malformed / tampered token -> 401
        self.assertEqual(
            self.client.get("/api/v1/requests", headers=self._auth("bad.token.sig")).status_code,
            401,
        )
        tampered = self.cust_a_token[:-4] + "XXXX"
        self.assertEqual(
            self.client.get("/api/v1/requests", headers=self._auth(tampered)).status_code,
            401,
        )
        # Expired token -> 401
        expired = create_access_token("user-exp", "customer", customer_id="CUST-A", expires_in_seconds=-10)
        r_exp = self.client.get("/api/v1/requests", headers=self._auth(expired))
        self.assertEqual(r_exp.status_code, 401)
        self.assertIn("expired", r_exp.json()["detail"].lower())

        # Development token rejected in production environment
        with patch.dict(
            os.environ,
            {
                "APP_ENV": "production",
                "AUTH_SECRET_KEY": "ProdTest-9xK2#mQ7$vL4@pR8!wZ5&nB3*jF6",
            },
        ):
            dev_tok = create_access_token("user-dev", "customer", customer_id="CUST-A", env="development")
            r_prod = self.client.get("/api/v1/requests", headers=self._auth(dev_tok))
            self.assertEqual(r_prod.status_code, 401)
            prod_tok = create_access_token("user-prod", "customer", customer_id="CUST-A", env="production")
            r_ok = self.client.get("/api/v1/requests", headers=self._auth(prod_tok))
            self.assertEqual(r_ok.status_code, 200)

    def test_customer_ownership_and_request_type_validation(self) -> None:
        # Invalid request_type -> 422
        r_bad = self.client.post(
            "/api/v1/requests",
            headers=self._auth(self.cust_a_token),
            json={"customer_id": "CUST-A", "request_type": "not_official"},
        )
        self.assertEqual(r_bad.status_code, 422)

        # Customer A cannot submit on behalf of Customer B -> 403
        r_forbid_sub = self.client.post(
            "/api/v1/requests",
            headers=self._auth(self.cust_a_token),
            json={"customer_id": "CUST-B", "request_type": "payment_change"},
        )
        self.assertEqual(r_forbid_sub.status_code, 403)

        # Customer A submits valid request
        r_a = self.client.post(
            "/api/v1/requests",
            headers={**self._auth(self.cust_a_token), "Idempotency-Key": "http-idem-1"},
            json={"customer_id": "CUST-A", "request_type": "documents_needed"},
        )
        self.assertEqual(r_a.status_code, 201)
        req_id = r_a.json()["request_id"]

        # Duplicate with same Idempotency-Key returns same request_id
        r_dup = self.client.post(
            "/api/v1/requests",
            headers={**self._auth(self.cust_a_token), "Idempotency-Key": "http-idem-1"},
            json={"customer_id": "CUST-A", "request_type": "documents_needed"},
        )
        self.assertEqual(r_dup.status_code, 201)
        self.assertEqual(r_dup.json()["request_id"], req_id)

        # Customer B cannot view Customer A's request, notifications, or list Customer A
        self.assertEqual(
            self.client.get(f"/api/v1/requests/{req_id}", headers=self._auth(self.cust_b_token)).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(f"/api/v1/requests/{req_id}/notifications", headers=self._auth(self.cust_b_token)).status_code,
            403,
        )
        self.assertEqual(
            self.client.get("/api/v1/requests?customer_id=CUST-A", headers=self._auth(self.cust_b_token)).status_code,
            403,
        )
        # Customer A cannot access employee queue or audit endpoint -> 403
        self.assertEqual(
            self.client.get("/api/v1/employee/queue", headers=self._auth(self.cust_a_token)).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(f"/api/v1/requests/{req_id}/audit", headers=self._auth(self.cust_a_token)).status_code,
            403,
        )

    def test_end_to_end_clarification_lsa_review_rm_decision_audit_and_notifications(self) -> None:
        cust1_tok = create_access_token("user-cust-001", "customer", customer_id="CUST-001")
        cust2_tok = create_access_token("user-cust-002", "customer", customer_id="CUST-002")

        # 1. Customer CUST-001 submits payment_date_change missing requested_new_date (real CSV loan LOAN-001)
        r_sub = self.client.post(
            "/api/v1/requests",
            headers=self._auth(cust1_tok),
            json={
                "customer_id": "CUST-001",
                "request_type": "payment_date_change",
                "context": {"loan_id": "LOAN-001"},
            },
        )
        self.assertEqual(r_sub.status_code, 201, r_sub.text)
        body_sub = r_sub.json()
        req_id = body_sub["request_id"]
        self.assertEqual(body_sub["status"], "awaiting_approval")
        self.assertEqual(body_sub["review_stage"], "pending_lsa_review")
        self.assertEqual(body_sub["eligibility_status"], "cannot_determine")

        # 2. Employee queue shows case
        r_q = self.client.get("/api/v1/employee/queue", headers=self._auth(self.lsa_token))
        self.assertEqual(r_q.status_code, 200)
        self.assertTrue(any(item["request_id"] == req_id for item in r_q.json()))

        # 3. LSA CANNOT approve or reject -> 403
        r_lsa_forbid = self.client.post(
            f"/api/v1/requests/{req_id}/decision",
            headers=self._auth(self.lsa_token),
            json={"decision": "approve", "feedback": "LSA cannot approve"},
        )
        self.assertEqual(r_lsa_forbid.status_code, 403)

        # 4. RM CANNOT bypass mandatory LSA review -> 409 Conflict
        r_rm_bypass = self.client.post(
            f"/api/v1/requests/{req_id}/decision",
            headers=self._auth(self.rm_token),
            json={"decision": "approve", "feedback": "Bypass attempt"},
        )
        self.assertEqual(r_rm_bypass.status_code, 409)

        # 5. LSA requests clarification -> awaiting_info
        r_clar_req = self.client.post(
            f"/api/v1/requests/{req_id}/review",
            headers=self._auth(self.lsa_token),
            json={
                "action": "clarify",
                "clarification_prompt": "Provide requested_new_date (YYYY-MM-DD)",
                "missing_fields": ["requested_new_date"],
            },
        )
        self.assertEqual(r_clar_req.status_code, 200)
        self.assertEqual(r_clar_req.json()["status"], "awaiting_info")

        # CUST-002 cannot clarify CUST-001's request -> 403
        self.assertEqual(
            self.client.post(
                f"/api/v1/requests/{req_id}/clarify",
                headers=self._auth(cust2_tok),
                json={"response": {"requested_new_date": "2027-01-12"}},
            ).status_code,
            403,
        )

        # CUST-001 submits clarification -> resumes workflow -> awaiting_approval (eligible)
        r_clar_sub = self.client.post(
            f"/api/v1/requests/{req_id}/clarify",
            headers=self._auth(cust1_tok),
            json={"response": {"requested_new_date": "2027-01-12", "request_date": "2026-12-10"}},
        )
        self.assertEqual(r_clar_sub.status_code, 200, r_clar_sub.text)
        self.assertEqual(r_clar_sub.json()["status"], "awaiting_approval")
        self.assertEqual(r_clar_sub.json()["eligibility_status"], "eligible")

        # 6. RM cannot perform LSA review -> 403
        self.assertEqual(
            self.client.post(
                f"/api/v1/requests/{req_id}/review",
                headers=self._auth(self.rm_token),
                json={"action": "complete_review", "notes": "RM spoofing LSA"},
            ).status_code,
            403,
        )

        # 7. LSA completes mandatory review -> pending_rm_decision
        r_lsa_ok = self.client.post(
            f"/api/v1/requests/{req_id}/review",
            headers=self._auth(self.lsa_token),
            json={"action": "complete_review", "notes": "All date checks verified"},
        )
        self.assertEqual(r_lsa_ok.status_code, 200)
        self.assertTrue(r_lsa_ok.json()["lsa_review_completed"])
        self.assertEqual(r_lsa_ok.json()["review_stage"], "pending_rm_decision")

        # 8. RM approves -> final status 'approved' (preserved after notification)
        r_rm_ok = self.client.post(
            f"/api/v1/requests/{req_id}/decision",
            headers=self._auth(self.rm_token),
            json={"decision": "approve", "feedback": "Approved by RM"},
        )
        self.assertEqual(r_rm_ok.status_code, 200)
        self.assertEqual(r_rm_ok.json()["status"], "approved")
        self.assertEqual(r_rm_ok.json()["decision"], "approved")

        # 9. Verify notifications & full audit history
        r_notifs = self.client.get(
            f"/api/v1/requests/{req_id}/notifications",
            headers=self._auth(cust1_tok),
        )
        self.assertEqual(r_notifs.status_code, 200)
        self.assertTrue(any(n["status_at_notification"] == "approved" for n in r_notifs.json()))

        # Re-read request confirms status stayed 'approved' (not overwritten with 'resolved')
        r_final = self.client.get(f"/api/v1/requests/{req_id}", headers=self._auth(cust1_tok))
        self.assertEqual(r_final.status_code, 200)
        self.assertEqual(r_final.json()["status"], "approved")

        r_audit = self.client.get(f"/api/v1/requests/{req_id}/audit", headers=self._auth(self.rm_token))
        self.assertEqual(r_audit.status_code, 200)
        event_types = [ev["event_type"] for ev in r_audit.json()]
        self.assertIn("request_submitted", event_types)
        self.assertIn("policy_citation", event_types)
        self.assertIn("recommendation", event_types)
        self.assertIn("clarification_requested", event_types)
        self.assertIn("clarification_submitted", event_types)
        self.assertIn("employee_review", event_types)
        self.assertIn("employee_decision", event_types)

    def test_p0_security_rejects_fixture_injection_unowned_loans_unallowlisted_clarify_and_same_actor_rm(self) -> None:
        cust1_tok = create_access_token("user-cust-001", "customer", customer_id="CUST-001")

        # 1. Fixture injection keys in request context rejected -> 422
        for bad_ctx in (
            {"loan_id": "LOAN-001", "supplied_loan_data": {"dti_ratio": 5.0}},
            {"supplied_customer_data": {"customer_id": "CUST-001"}},
            {"supplied_payment_history": [{"amount": 100}]},
            {"payment_change_evidence": True},
            {"require_clarification": True},
        ):
            r_inj = self.client.post(
                "/api/v1/requests",
                headers=self._auth(cust1_tok),
                json={"customer_id": "CUST-001", "request_type": "loan_modification", "context": bad_ctx},
            )
            self.assertEqual(r_inj.status_code, 422, f"Expected 422 for {bad_ctx}, got {r_inj.status_code}")

        # 2. Unowned / nonexistent loan_id rejected BEFORE creating a workflow request row
        before_count = len(self.app.state.workflow_runner.store.list_requests(customer_id="CUST-001"))
        r_other_loan = self.client.post(
            "/api/v1/requests",
            headers=self._auth(cust1_tok),
            json={"customer_id": "CUST-001", "request_type": "loan_modification", "context": {"loan_id": "LOAN-003"}},
        )
        self.assertEqual(r_other_loan.status_code, 403)
        r_missing_loan = self.client.post(
            "/api/v1/requests",
            headers=self._auth(cust1_tok),
            json={"customer_id": "CUST-001", "request_type": "loan_modification", "context": {"loan_id": "LOAN-9999"}},
        )
        self.assertEqual(r_missing_loan.status_code, 404)
        after_count = len(self.app.state.workflow_runner.store.list_requests(customer_id="CUST-001"))
        self.assertEqual(after_count, before_count)

        # 3. Create valid request and move to awaiting_info to test clarification schema & loan ownership
        r_ok = self.client.post(
            "/api/v1/requests",
            headers=self._auth(cust1_tok),
            json={"customer_id": "CUST-001", "request_type": "payment_date_change"},
        )
        self.assertEqual(r_ok.status_code, 201, r_ok.text)
        req_id = r_ok.json()["request_id"]

        shared_lsa_tok = create_access_token("emp-shared-01", "loan_servicing_agent")
        shared_rm_tok = create_access_token("emp-shared-01", "relationship_manager")

        r_clr = self.client.post(
            f"/api/v1/requests/{req_id}/review",
            headers=self._auth(shared_lsa_tok),
            json={"action": "clarify", "clarification_prompt": "Please specify loan_id and requested_new_date"},
        )
        self.assertEqual(r_clr.status_code, 200)

        # Disallowed clarification keys -> 422
        for bad_clar in (
            {"customer_id": "CUST-002", "customer_response": "spoof"},
            {"supplied_loan_data": {"age_months": 99}},
            {"decision": "approved", "customer_response": "override"},
        ):
            r_bad_c = self.client.post(
                f"/api/v1/requests/{req_id}/clarify",
                headers=self._auth(cust1_tok),
                json={"response": bad_clar},
            )
            self.assertEqual(r_bad_c.status_code, 422)

        # Clarifying with another customer's loan_id -> 403 before updating workflow
        r_unowned_c = self.client.post(
            f"/api/v1/requests/{req_id}/clarify",
            headers=self._auth(cust1_tok),
            json={"response": {"loan_id": "LOAN-003", "requested_new_date": "2027-01-12"}},
        )
        self.assertEqual(r_unowned_c.status_code, 403)
        self.assertEqual(self.app.state.workflow_runner.store.get_request(req_id)["status"], "awaiting_info")

        # Valid clarification with owned loan_id -> 200
        r_good_c = self.client.post(
            f"/api/v1/requests/{req_id}/clarify",
            headers=self._auth(cust1_tok),
            json={"response": {"loan_id": "LOAN-001", "requested_new_date": "2027-01-12", "request_date": "2026-12-10"}},
        )
        self.assertEqual(r_good_c.status_code, 200)

        # 4. LSA review by emp-shared-01; same actor CANNOT approve/reject as RM -> 403
        self.assertEqual(
            self.client.post(
                f"/api/v1/requests/{req_id}/review",
                headers=self._auth(shared_lsa_tok),
                json={"action": "complete_review", "notes": "Reviewed"},
            ).status_code,
            200,
        )
        r_same_rm = self.client.post(
            f"/api/v1/requests/{req_id}/decision",
            headers=self._auth(shared_rm_tok),
            json={"decision": "approve", "feedback": "Same employee RM attempt"},
        )
        self.assertEqual(r_same_rm.status_code, 403)

        # Distinct RM succeeds -> 200
        r_other_rm = self.client.post(
            f"/api/v1/requests/{req_id}/decision",
            headers=self._auth(self.rm_token),
            json={"decision": "approve", "feedback": "Independent RM signoff"},
        )
        self.assertEqual(r_other_rm.status_code, 200)
        self.assertEqual(r_other_rm.json()["status"], "approved")


if __name__ == "__main__":
    unittest.main(verbosity=2)
