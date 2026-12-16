from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from backend.app.core.auth import create_access_token, decode_access_token
from backend.app.main import create_app
from backend.app.workflows.loan_workflow import LoanWorkflowRunner


class FinalMember1VerificationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "final_verify.db"
        self.app = create_app()
        self.app.state.workflow_runner = LoanWorkflowRunner(db_path=self.db_path)
        self.client = TestClient(self.app)
        self.cust_token = create_access_token("cust-user-1", "customer", customer_id="CUST-E2E")
        self.lsa_token = create_access_token("lsa-user-1", "loan_servicing_agent")
        self.rm_token = create_access_token("rm-user-1", "relationship_manager")

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    @staticmethod
    def _auth(tok: str) -> dict:
        return {"Authorization": f"Bearer {tok}"}

    def test_dev_token_cli_and_production_block(self) -> None:
        env = dict(os.environ)
        env["APP_ENV"] = "development"
        env["AUTH_SECRET_KEY"] = "cli-test-secret-only"
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "backend.app.core.auth",
                "--role",
                "loan_servicing_agent",
                "--actor-id",
                "lsa-cli-1",
            ],
            capture_output=True,
            text=True,
            env=env,
            timeout=10,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        token = proc.stdout.strip()
        with patch.dict(os.environ, {"APP_ENV": "development", "AUTH_SECRET_KEY": "cli-test-secret-only"}):
            user = decode_access_token(token)
            self.assertEqual(user.role, "loan_servicing_agent")
            self.assertEqual(user.actor_id, "lsa-cli-1")

        # Refuses in production
        env_prod = dict(os.environ)
        env_prod["APP_ENV"] = "production"
        proc_prod = subprocess.run(
            [
                sys.executable,
                "-m",
                "backend.app.core.auth",
                "--role",
                "loan_servicing_agent",
                "--actor-id",
                "lsa-cli-1",
            ],
            capture_output=True,
            text=True,
            env=env_prod,
            timeout=10,
        )
        self.assertNotEqual(proc_prod.returncode, 0)

    def test_health_ready_cors_and_db_error_handling(self) -> None:
        rh = self.client.get("/api/v1/health", headers={"Origin": "http://localhost:5173"})
        self.assertEqual(rh.status_code, 200)
        self.assertEqual(rh.headers.get("access-control-allow-origin"), "http://localhost:5173")
        self.assertTrue(rh.json()["sqlite_ready"])
        self.assertTrue(rh.json()["rag_ready"])

        rr = self.client.get("/api/v1/ready")
        self.assertEqual(rr.status_code, 200)
        self.assertEqual(rr.json()["status"], "ready")

        # Simulated SQLite outage returns 503 safely
        with patch.object(self.app.state.workflow_runner.store, "check_health", return_value=False):
            rr_down = self.client.get("/api/v1/ready")
            self.assertEqual(rr_down.status_code, 503)

        with patch.object(
            self.app.state.workflow_runner.store,
            "get_request",
            side_effect=sqlite3.OperationalError("simulated disk error"),
        ):
            r_err = self.client.get("/api/v1/requests/any-id", headers=self._auth(self.lsa_token))
            self.assertEqual(r_err.status_code, 503)

    def test_all_five_request_types_explainability_and_rm_reject_escalate(self) -> None:
        for rt in (
            "payment_change",
            "payment_deferral",
            "payment_date_change",
            "loan_modification",
            "documents_needed",
        ):
            r = self.client.post(
                "/api/v1/requests",
                headers=self._auth(self.cust_token),
                json={"customer_id": "CUST-E2E", "request_type": rt},
            )
            self.assertEqual(r.status_code, 201, r.text)
            body = r.json()
            ex = body["explainability"]
            self.assertIsNotNone(ex)
            for key in (
                "verified_facts",
                "deterministic_calculations",
                "policy_evidence",
                "unknown_information",
                "ai_narrative_summary",
                "ai_summary_status",
                "human_decision_authority",
            ):
                self.assertIn(key, ex)

        # Exercise RM escalate + reject with feedback on the last request
        req_id = body["request_id"]
        self.assertEqual(
            self.client.post(
                f"/api/v1/requests/{req_id}/review",
                headers=self._auth(self.lsa_token),
                json={"action": "complete_review", "notes": "Reviewed"},
            ).status_code,
            200,
        )
        r_esc = self.client.post(
            f"/api/v1/requests/{req_id}/decision",
            headers=self._auth(self.rm_token),
            json={"decision": "escalate", "feedback": "Need senior policy guidance"},
        )
        self.assertEqual(r_esc.status_code, 200)
        self.assertTrue(r_esc.json()["escalation_required"])

        # Reject without feedback -> 400
        self.assertEqual(
            self.client.post(
                f"/api/v1/requests/{req_id}/decision",
                headers=self._auth(self.rm_token),
                json={"decision": "reject", "feedback": "  "},
            ).status_code,
            400,
        )
        # Reject with feedback -> 200, stays rejected
        r_rej = self.client.post(
            f"/api/v1/requests/{req_id}/decision",
            headers=self._auth(self.rm_token),
            json={"decision": "reject", "feedback": "Insufficient documentation"},
        )
        self.assertEqual(r_rej.status_code, 200)
        self.assertEqual(r_rej.json()["status"], "rejected")

    def test_exponential_backoff_and_optional_llm_fallback(self) -> None:
        # 1. Exponential backoff values recorded across 3 failed attempts
        def always_fail(*args, **kwargs):
            raise RuntimeError("transient gateway error")

        runner_retry = LoanWorkflowRunner(
            db_path=self.db_path,
            investigate_fn=always_fail,
            retry_backoff_base_seconds=0.01,
        )
        rec, _ = runner_retry.start_request(customer_id="CUST-BO", request_type="payment_change")
        err_events = [
            e for e in runner_retry.store.get_audit_events(rec["request_id"])
            if e["event_type"] == "tool_error"
        ]
        self.assertEqual(len(err_events), 3)
        self.assertEqual([e["payload"]["backoff_seconds"] for e in err_events], [0.01, 0.02, 0.0])

        # 2. Optional LLM summary succeeds when client returns text
        mock_llm = MagicMock()
        mock_llm.generate.return_value = "Evidence retrieved cleanly; awaiting employee review."
        runner_llm_ok = LoanWorkflowRunner(
            db_path=self.db_path,
            enable_llm_summary=True,
            llm_client=mock_llm,
        )
        rec_ok, _ = runner_llm_ok.start_request(customer_id="CUST-LLM-OK", request_type="loan_modification")
        self.assertEqual(rec_ok["state"]["explainability"]["ai_summary_status"], "generated")
        self.assertEqual(
            rec_ok["state"]["explainability"]["ai_narrative_summary"],
            "Evidence retrieved cleanly; awaiting employee review.",
        )

        # 3. Optional LLM summary degrades gracefully when gateway is unavailable
        mock_llm_down = MagicMock()
        mock_llm_down.generate.side_effect = ConnectionError("FreeLLMAPI gateway unavailable")
        runner_llm_down = LoanWorkflowRunner(
            db_path=self.db_path,
            enable_llm_summary=True,
            llm_client=mock_llm_down,
        )
        rec_down, _ = runner_llm_down.start_request(customer_id="CUST-LLM-DOWN", request_type="loan_modification")
        self.assertEqual(rec_down["status"], "awaiting_approval")
        self.assertIn("gateway_unavailable", rec_down["state"]["explainability"]["ai_summary_status"])
        self.assertIsNone(rec_down["state"]["explainability"]["ai_narrative_summary"])

    def test_pdf_text_normalization_and_clean_rag_citations(self) -> None:
        from backend.app.rag import pdf_loader, vector_store

        sample = (
            "FICTIONAL \xe2\x80\x93 policy: Loan â\x89¥ 12 mo; DTI â‰⁄ 50%; "
            "threshold â\x89¤ 20 (fictional â€“ assumption)."
        )
        cleaned = pdf_loader.normalize_pdf_text(sample)
        self.assertIn("–", cleaned)
        self.assertIn("≥ 12 mo", cleaned)
        self.assertIn("≤ 50%", cleaned)
        self.assertIn("≤ 20", cleaned)
        self.assertNotIn("â", cleaned)

        loaded = pdf_loader.load_all_policies(Path("backend/data/policies"))
        self.assertEqual(len(loaded), 5)
        for fname, result in loaded.items():
            self.assertTrue(result.success, fname)
            self.assertNotIn("â€", result.text)
            self.assertNotIn("â‰", result.text)

        search_res = vector_store.search_policies("Loan modification DTI ratio 50%", n_results=3)
        self.assertFalse(search_res["no_evidence"])
        joined = "\n".join(r["text"] for r in search_res["results"])
        self.assertIn("≥ 12 months", joined)
        self.assertIn("≤ 50%", joined)
        self.assertNotIn("â‰", joined)
        self.assertNotIn("â€", joined)


if __name__ == "__main__":
    unittest.main(verbosity=2)
