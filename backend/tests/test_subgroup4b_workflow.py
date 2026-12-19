from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from backend.app.agents import policy_agent
from backend.app.tools.approval_tool import (
    AuthorizationActionError,
    InvalidApprovalActionError,
    ReviewPrerequisiteError,
)
from langgraph.types import Command
from backend.app.workflows.loan_workflow import ClarificationError, LoanWorkflowRunner
from backend.app.workflows.persistence import get_sqlite_saver
from backend.app.workflows.state import ReviewStage, StateStatus


class Subgroup4BWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "workflow_4b.db"
        self.runner = LoanWorkflowRunner(db_path=self.db_path)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_all_five_request_types_pending_csv_honest_cannot_determine(self) -> None:
        for rt in (
            "payment_change",
            "payment_deferral",
            "payment_date_change",
            "loan_modification",
            "documents_needed",
        ):
            rec, created = self.runner.start_request(
                customer_id=f"CUST-{rt}",
                request_type=rt,
                context={"loan_id": f"LOAN-{rt}"},
            )
            self.assertTrue(created)
            self.assertEqual(rec["status"], StateStatus.AWAITING_APPROVAL.value)
            self.assertEqual(rec["review_stage"], ReviewStage.PENDING_LSA_REVIEW.value)
            state = rec["state"]
            self.assertEqual(state["eligibility_status"], "cannot_determine")
            self.assertTrue(len(state["policy_findings"]) > 0)
            self.assertEqual(state["calculation_results"].get("integration_status"), "csv_loaded")
            # Never auto-approved or auto-rejected by AI
            self.assertIsNone(state.get("decision"))

    def test_checkpoint_persistence_and_recovery_across_runner_restart(self) -> None:
        injected_fixtures = {
            "customer_id": "SYNTH-CUST-REC",
            "loan_id": "SYNTH-LOAN-REC",
            "loan_data": {
                "loan_id": "SYNTH-LOAN-REC",
                "customer_id": "SYNTH-CUST-REC",
                "age_months": 18,
                "on_time_emi_count": 15,
                "dti_ratio": 42.0,
                "payment_extensions_last_12m": 0,
                "principal": 100000,
                "annual_rate": 10,
                "term_months": 12,
            },
        }
        di_runner = LoanWorkflowRunner(db_path=self.db_path, test_fixtures=injected_fixtures)
        rec, _ = di_runner.start_request(
            customer_id="SYNTH-CUST-REC",
            request_type="loan_modification",
            context={"loan_id": "SYNTH-LOAN-REC"},
        )
        req_id = rec["request_id"]
        self.assertEqual(rec["state"]["eligibility_status"], "eligible")

        # Simulate process restart with a brand-new runner instance
        recovered_runner = LoanWorkflowRunner(db_path=self.db_path, test_fixtures=injected_fixtures)
        snap = recovered_runner.get_checkpoint_snapshot(req_id)
        self.assertEqual(snap["next"], ("lsa_review_gate",))

        # RM bypass must be blocked before LSA review
        with self.assertRaises(ReviewPrerequisiteError):
            recovered_runner.submit_rm_decision(req_id, "rm-1", decision="approve", feedback="try bypass")

        # Complete LSA review -> advances checkpoint to rm_decision_gate
        after_lsa = recovered_runner.submit_lsa_review(
            req_id, reviewer_id="lsa-1", action="complete_review", notes="Evidence verified"
        )
        self.assertTrue(after_lsa["lsa_review_completed"])
        self.assertEqual(after_lsa["review_stage"], ReviewStage.PENDING_RM_DECISION.value)
        self.assertEqual(recovered_runner.get_checkpoint_snapshot(req_id)["next"], ("rm_decision_gate",))

        # RM approves -> status remains 'approved' even after notification
        final_rec = recovered_runner.submit_rm_decision(
            req_id, manager_id="rm-1", decision="approve", feedback="Approved per policy"
        )
        self.assertEqual(final_rec["status"], StateStatus.APPROVED.value)
        self.assertEqual(recovered_runner.store.get_request(req_id)["status"], StateStatus.APPROVED.value)
        self.assertEqual(recovered_runner.get_checkpoint_snapshot(req_id)["next"], ())

    def test_clarification_pause_and_resume_skips_completed_policy_rag_and_avoids_duplicate_audit(self) -> None:
        policy_calls = {"count": 0}

        def tracked_policy(query: str, request_type: str | None = None):
            policy_calls["count"] += 1
            return policy_agent.retrieve_policy(query=query, request_type=request_type)

        runner = LoanWorkflowRunner(
            db_path=self.db_path,
            policy_fn=tracked_policy,
            test_fixtures={
                "customer_id": "SYNTH-CUST-CLAR",
                "loan_id": "SYNTH-LOAN-CLAR",
                "loan_data": {
                    "loan_id": "SYNTH-LOAN-CLAR",
                    "customer_id": "SYNTH-CUST-CLAR",
                    "last_payment_date_change_monthsago": 8,
                    "original_due_date": "2026-06-05",
                    "request_date": "2026-05-25",
                    "total_payment_date_changes": 1,
                },
            },
        )
        rec, _ = runner.start_request(
            customer_id="SYNTH-CUST-CLAR",
            request_type="payment_date_change",
            context={"loan_id": "SYNTH-LOAN-CLAR"},
        )
        req_id = rec["request_id"]
        self.assertEqual(policy_calls["count"], 1)
        self.assertEqual(rec["state"]["eligibility_status"], "cannot_determine")

        # LSA requests customer clarification
        awaiting = runner.submit_lsa_review(
            req_id,
            reviewer_id="lsa-1",
            action="clarify",
            clarification_prompt="Please provide your requested_new_date (YYYY-MM-DD).",
            missing_fields=["requested_new_date"],
        )
        self.assertEqual(awaiting["status"], StateStatus.AWAITING_INFO.value)

        # Customer submits clarification -> policy RAG must NOT run a second time
        resumed = runner.submit_clarification(
            req_id,
            customer_id="SYNTH-CUST-CLAR",
            response_payload={"requested_new_date": "2026-06-25"},
        )
        self.assertEqual(policy_calls["count"], 1)
        self.assertEqual(resumed["status"], StateStatus.AWAITING_APPROVAL.value)
        self.assertEqual(resumed["state"]["eligibility_status"], "eligible")

        events = runner.store.get_audit_events(req_id)
        policy_events = [e for e in events if e["event_type"] == "policy_citation"]
        self.assertEqual(len(policy_events), 1)

        # Complete LSA review and RM rejection (must require feedback)
        runner.submit_lsa_review(req_id, reviewer_id="lsa-1", notes="Re-reviewed with clarified date")
        with self.assertRaises(InvalidApprovalActionError):
            runner.submit_rm_decision(req_id, "rm-1", decision="reject", feedback=" ")
        rejected = runner.submit_rm_decision(
            req_id, "rm-1", decision="reject", feedback="Declined due to manual risk override"
        )
        self.assertEqual(rejected["status"], StateStatus.REJECTED.value)

    def test_missing_policy_evidence_triggers_escalation_and_skips_eligibility(self) -> None:
        elig_called = {"count": 0}

        def no_evidence_policy(query: str, request_type: str | None = None):
            return {
                "passages": [],
                "references": [],
                "explanation": "No relevant policy passages found.",
                "no_evidence": True,
                "escalation_required": True,
                "limitations": "Escalate",
            }

        def track_elig(*args, **kwargs):
            elig_called["count"] += 1
            return {}

        runner = LoanWorkflowRunner(
            db_path=self.db_path,
            policy_fn=no_evidence_policy,
            eligibility_fn=track_elig,
        )
        rec, _ = runner.start_request(
            customer_id="CUST-NOPOL",
            request_type="loan_modification",
            context={"loan_id": "LOAN-NOPOL"},
        )
        self.assertEqual(elig_called["count"], 0)
        self.assertTrue(rec["escalation_required"])
        self.assertEqual(rec["state"]["eligibility_status"], "cannot_determine")
        self.assertIn("ESCALATION", rec["state"]["recommendation"])

    def test_three_attempt_retry_behavior_succeeds_and_exhausts_safely(self) -> None:
        attempts_transient = {"n": 0}

        def flaky_then_ok(request_type: str, customer_id: str, loan_id: str | None = None):
            attempts_transient["n"] += 1
            if attempts_transient["n"] < 3:
                raise RuntimeError(f"Transient outage #{attempts_transient['n']}")
            return {
                "customer_profile": None,
                "loan_details": None,
                "payment_history": [],
                "missing_information": ["pending_member2_csv"],
                "evidence": [],
                "integration_status": "pending_member2_csv",
            }

        runner_ok = LoanWorkflowRunner(db_path=self.db_path, investigate_fn=flaky_then_ok)
        rec_ok, _ = runner_ok.start_request(customer_id="CUST-RETRY-OK", request_type="payment_change")
        self.assertEqual(attempts_transient["n"], 3)
        self.assertIsNone(rec_ok["state"].get("last_error"))
        err_events = [e for e in runner_ok.store.get_audit_events(rec_ok["request_id"]) if e["event_type"] == "tool_error"]
        self.assertEqual(len(err_events), 2)

        attempts_fail = {"n": 0}

        def always_fails(request_type: str, customer_id: str, loan_id: str | None = None):
            attempts_fail["n"] += 1
            raise RuntimeError("Persistent downstream timeout")

        runner_fail = LoanWorkflowRunner(db_path=self.db_path, investigate_fn=always_fails)
        rec_fail, _ = runner_fail.start_request(customer_id="CUST-RETRY-FAIL", request_type="payment_deferral")
        self.assertEqual(attempts_fail["n"], 3)
        self.assertTrue(rec_fail["escalation_required"])
        self.assertEqual(rec_fail["state"]["retry_count"], 3)
        self.assertIn("Persistent downstream timeout", rec_fail["state"]["last_error"])
        self.assertEqual(rec_fail["status"], StateStatus.AWAITING_APPROVAL.value)
        fail_events = [e for e in runner_fail.store.get_audit_events(rec_fail["request_id"]) if e["event_type"] == "tool_error"]
        self.assertEqual(len(fail_events), 3)

    def test_p0_context_fixture_injection_ignored_and_direct_graph_rm_separation_of_duty(self) -> None:
        # 1. Context-injected supplied_* fixtures must be ignored by LoanWorkflowRunner
        rec, _ = self.runner.start_request(
            customer_id="CUST-NO-LOAN-SYNTH",
            request_type="loan_modification",
            context={
                "loan_id": "LOAN-FAKE",
                "supplied_loan_data": {
                    "age_months": 24,
                    "on_time_emi_count": 24,
                    "dti_ratio": 10.0,
                    "payment_extensions_last_12m": 0,
                },
            },
        )
        self.assertEqual(rec["state"]["calculation_results"]["integration_status"], "csv_loaded")
        self.assertEqual(rec["state"]["eligibility_status"], "cannot_determine")

        # 2. Disallowed clarification fields fail schema validation inside runner
        req_id = rec["request_id"]
        awaiting = self.runner.submit_lsa_review(
            req_id,
            reviewer_id="emp-same-01",
            action="clarify",
            clarification_prompt="Provide loan_id",
        )
        self.assertEqual(awaiting["status"], StateStatus.AWAITING_INFO.value)
        with self.assertRaises(ClarificationError):
            self.runner.submit_clarification(
                req_id,
                customer_id="CUST-NO-LOAN-SYNTH",
                response_payload={"customer_id": "CUST-OTHER", "customer_response": "hijack"},
            )
        resumed = self.runner.submit_clarification(
            req_id,
            customer_id="CUST-NO-LOAN-SYNTH",
            response_payload={"customer_response": "No loan yet"},
        )
        self.assertEqual(resumed["status"], StateStatus.AWAITING_APPROVAL.value)

        # 3. Same employee cannot make final RM decision via runner (checkpoint stays clean for distinct RM)
        self.runner.submit_lsa_review(req_id, reviewer_id="emp-same-01", notes="LSA verified")
        with self.assertRaises(AuthorizationActionError):
            self.runner.submit_rm_decision(req_id, manager_id="emp-same-01", decision="approve", feedback="Self approve")

        done = self.runner.submit_rm_decision(
            req_id, manager_id="rm-distinct-99", decision="approve", feedback="Independent RM signoff"
        )
        self.assertEqual(done["status"], StateStatus.APPROVED.value)

        # 4. Direct LangGraph compiled.invoke(Command(resume=...)) ALSO enforces separation of duty
        rec_2, _ = self.runner.start_request(
            customer_id="CUST-NO-LOAN-SYNTH-2",
            request_type="loan_modification",
        )
        req_id_2 = rec_2["request_id"]
        self.runner.submit_lsa_review(req_id_2, reviewer_id="emp-same-02", notes="LSA verified")
        config_2 = {"configurable": {"thread_id": req_id_2}}
        with get_sqlite_saver(self.db_path) as saver:
            compiled = self.runner._build_graph(saver)
            with self.assertRaises(AuthorizationActionError):
                compiled.invoke(
                    Command(
                        resume={
                            "role": "relationship_manager",
                            "actor_id": "emp-same-02",
                            "decision": "approve",
                            "feedback": "Direct graph bypass",
                        }
                    ),
                    config=config_2,
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
