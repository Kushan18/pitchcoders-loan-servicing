from __future__ import annotations

import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from backend.app.tools.approval_tool import (
    AuthorizationActionError,
    InvalidApprovalActionError,
    ReviewPrerequisiteError,
    get_employee_queue,
    record_lsa_review,
    submit_rm_decision,
)
from backend.app.workflows.persistence import (
    ConcurrencyConflictError,
    IdempotencyConflictError,
    WorkflowStore,
    get_connection,
    get_sqlite_saver,
)
from backend.app.workflows.state import (
    ReviewStage,
    StateStatus,
    WorkflowState,
    create_state,
    update_status,
    validate_transition,
)


class Subgroup4APersistenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_workflow.db"
        self.store = WorkflowStore(self.db_path)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def _move_to_awaiting_approval(self, customer_id: str = "CUST-001", request_type: str = "loan_modification") -> dict:
        rec, _ = self.store.create_request(customer_id=customer_id, request_type=request_type)
        state = dict(rec["state"])
        update_status(state, StateStatus.UNDER_INVESTIGATION, actor="supervisor")
        rec = self.store.update_request_cas(rec["request_id"], rec["version"], state)
        state = dict(rec["state"])
        state["recommendation"] = "eligible"
        state["review_stage"] = ReviewStage.PENDING_LSA_REVIEW.value
        update_status(state, StateStatus.AWAITING_APPROVAL, actor="system")
        return self.store.update_request_cas(rec["request_id"], rec["version"], state)

    def test_state_transition_rules_preserve_terminal_decisions(self) -> None:
        self.assertEqual(
            validate_transition(StateStatus.SUBMITTED, StateStatus.UNDER_INVESTIGATION),
            StateStatus.UNDER_INVESTIGATION,
        )
        self.assertEqual(
            validate_transition(StateStatus.AWAITING_APPROVAL, StateStatus.APPROVED),
            StateStatus.APPROVED,
        )
        with self.assertRaises(ValueError):
            validate_transition(StateStatus.APPROVED, StateStatus.RESOLVED)
        with self.assertRaises(ValueError):
            validate_transition(StateStatus.REJECTED, StateStatus.RESOLVED)
        with self.assertRaises(ValueError):
            validate_transition(StateStatus.REJECTED, StateStatus.APPROVED)

    def test_official_sqlite_saver_interrupt_and_resume_across_connections(self) -> None:
        def build_graph(saver):
            g = StateGraph(WorkflowState)

            def step_one(state: WorkflowState):
                return {"recommendation": "review_required", "completed_stages": ["step_one"]}

            def human_gate(state: WorkflowState):
                decision = interrupt({"prompt": "Approve or reject?"})
                return {"decision": decision["action"], "status": StateStatus.APPROVED}

            g.add_node("step_one", step_one)
            g.add_node("human_gate", human_gate)
            g.add_edge(START, "step_one")
            g.add_edge("step_one", "human_gate")
            g.add_edge("human_gate", END)
            return g.compile(checkpointer=saver)

        config = {"configurable": {"thread_id": "thread-4a-001"}}
        with get_sqlite_saver(self.db_path) as saver1:
            graph1 = build_graph(saver1)
            paused = graph1.invoke(create_state(request_id="thread-4a-001", request_type="loan_modification"), config=config)
            self.assertIn("__interrupt__", paused)

        # Resume in a brand-new SqliteSaver connection
        with get_sqlite_saver(self.db_path) as saver2:
            graph2 = build_graph(saver2)
            resumed = graph2.invoke(Command(resume={"action": "approved"}), config=config)
            self.assertEqual(resumed["decision"], "approved")
            self.assertEqual(resumed["status"], StateStatus.APPROVED)
            self.assertEqual(resumed["completed_stages"], ["step_one"])

    def test_audit_events_are_strictly_append_only_at_db_level(self) -> None:
        rec, _ = self.store.create_request(customer_id="CUST-AUDIT", request_type="payment_change")
        req_id = rec["request_id"]
        self.store.append_audit_event(
            request_id=req_id,
            event_type="agent_finding",
            actor_id="policy_agent",
            actor_role="agent",
            summary="Cited payment_change_explanations.pdf page 1",
            idempotency_key="policy:attempt-1",
        )
        # Duplicate audit idempotency key must not duplicate row
        dup = self.store.append_audit_event(
            request_id=req_id,
            event_type="agent_finding",
            actor_id="policy_agent",
            actor_role="agent",
            summary="Cited payment_change_explanations.pdf page 1",
            idempotency_key="policy:attempt-1",
        )
        self.assertIsNone(dup)
        events = self.store.get_audit_events(req_id)
        self.assertEqual(len(events), 2)

        conn = get_connection(self.db_path)
        try:
            with self.assertRaises(sqlite3.DatabaseError):
                conn.execute("UPDATE audit_events SET summary = 'tampered' WHERE request_id = ?", (req_id,))
            with self.assertRaises(sqlite3.DatabaseError):
                conn.execute("DELETE FROM audit_events WHERE request_id = ?", (req_id,))
        finally:
            conn.close()

        # Verify rows untouched after failed tamper attempts
        events_after = self.store.get_audit_events(req_id)
        self.assertEqual(len(events_after), 2)
        self.assertEqual(events_after[1]["summary"], "Cited payment_change_explanations.pdf page 1")

    def test_idempotency_key_deduplication_and_payload_conflict(self) -> None:
        rec1, created1 = self.store.create_request(
            customer_id="CUST-IDEM",
            request_type="payment_deferral",
            context={"months": 1},
            idempotency_key="idem-key-123",
        )
        rec2, created2 = self.store.create_request(
            customer_id="CUST-IDEM",
            request_type="payment_deferral",
            context={"months": 1},
            idempotency_key="idem-key-123",
        )
        self.assertTrue(created1)
        self.assertFalse(created2)
        self.assertEqual(rec1["request_id"], rec2["request_id"])

        with self.assertRaises(IdempotencyConflictError):
            self.store.create_request(
                customer_id="CUST-IDEM",
                request_type="loan_modification",
                context={"months": 1},
                idempotency_key="idem-key-123",
            )

    def test_cas_conflict_and_multiprocess_concurrency(self) -> None:
        rec = self._move_to_awaiting_approval("CUST-CONC", "payment_date_change")
        req_id = rec["request_id"]
        stale_version = rec["version"]

        # First review succeeds and bumps version
        updated = record_lsa_review(
            self.store,
            request_id=req_id,
            reviewer_id="lsa-1",
            notes="Verified date gap calculation",
            expected_version=stale_version,
        )
        self.assertEqual(updated["version"], stale_version + 1)

        # Second concurrent caller with stale_version fails with ConcurrencyConflictError
        with self.assertRaises(ConcurrencyConflictError):
            record_lsa_review(
                self.store,
                request_id=req_id,
                reviewer_id="lsa-2",
                notes="Stale concurrent write",
                expected_version=stale_version,
            )

        # True two-process concurrent CAS race against the same SQLite DB
        worker_code = (
            "import sys\n"
            "from pathlib import Path\n"
            "from backend.app.workflows.persistence import WorkflowStore, ConcurrencyConflictError\n"
            "from backend.app.tools.approval_tool import submit_rm_decision\n"
            "db = Path(sys.argv[1])\n"
            "req_id = sys.argv[2]\n"
            "ver = int(sys.argv[3])\n"
            "mgr = sys.argv[4]\n"
            "store = WorkflowStore(db)\n"
            "try:\n"
            "    submit_rm_decision(store, req_id, mgr, decision='approve', feedback='ok', expected_version=ver)\n"
            "    print('WIN')\n"
            "except ConcurrencyConflictError:\n"
            "    print('CONFLICT')\n"
        )
        ver_rm = updated["version"]
        p1 = subprocess.Popen(
            [sys.executable, "-c", worker_code, str(self.db_path), req_id, str(ver_rm), "rm-proc-1"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        p2 = subprocess.Popen(
            [sys.executable, "-c", worker_code, str(self.db_path), req_id, str(ver_rm), "rm-proc-2"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        out1, err1 = p1.communicate(timeout=15)
        out2, err2 = p2.communicate(timeout=15)
        self.assertEqual(p1.returncode, 0, err1)
        self.assertEqual(p2.returncode, 0, err2)
        results = sorted([out1.strip(), out2.strip()])
        self.assertEqual(results, ["CONFLICT", "WIN"])

    def test_mandatory_lsa_review_before_rm_decision_and_terminal_preservation(self) -> None:
        rec = self._move_to_awaiting_approval("CUST-HITL", "loan_modification")
        req_id = rec["request_id"]

        # RM cannot bypass LSA review
        with self.assertRaises(ReviewPrerequisiteError):
            submit_rm_decision(self.store, req_id, "rm-01", decision="approve", feedback="Bypass attempt")
        with self.assertRaises(ReviewPrerequisiteError):
            submit_rm_decision(self.store, req_id, "rm-01", decision="reject", feedback="Bypass attempt")

        # LSA cannot perform RM decision
        with self.assertRaises(AuthorizationActionError):
            submit_rm_decision(
                self.store, req_id, "lsa-01", manager_role="loan_servicing_agent", decision="approve"
            )

        # Non-LSA cannot perform LSA review
        with self.assertRaises(AuthorizationActionError):
            record_lsa_review(self.store, req_id, "rm-01", reviewer_role="relationship_manager")

        # Complete LSA review
        queue = get_employee_queue(self.store)
        self.assertEqual(len(queue), 1)
        reviewed = record_lsa_review(self.store, req_id, "lsa-01", notes="Checked income & DTI evidence")
        self.assertTrue(reviewed["lsa_review_completed"])
        self.assertEqual(reviewed["review_stage"], ReviewStage.PENDING_RM_DECISION.value)

        # Rejection requires feedback
        with self.assertRaises(InvalidApprovalActionError):
            submit_rm_decision(self.store, req_id, "rm-01", decision="reject", feedback="   ")

        # RM rejects with feedback -> status stays 'rejected' (never overwritten with 'resolved')
        rejected = submit_rm_decision(
            self.store, req_id, "rm-01", decision="reject", feedback="DTI exceeds 50% threshold"
        )
        self.assertEqual(rejected["status"], StateStatus.REJECTED.value)
        self.assertEqual(rejected["state"]["decision"], "rejected")
        self.assertEqual(rejected["state"]["feedback"], "DTI exceeds 50% threshold")

        notifs = self.store.get_notifications(req_id)
        self.assertEqual(len(notifs), 1)
        self.assertEqual(notifs[0]["status_at_notification"], StateStatus.REJECTED.value)
        # Re-read request after notification to verify status remains 'rejected'
        self.assertEqual(self.store.get_request(req_id)["status"], StateStatus.REJECTED.value)

        # Verify separate approval case also preserves 'approved' after notification
        rec_app = self._move_to_awaiting_approval("CUST-APP", "payment_deferral")
        record_lsa_review(self.store, rec_app["request_id"], "lsa-01", notes="All deferral checks OK")
        approved = submit_rm_decision(
            self.store, rec_app["request_id"], "rm-01", decision="approve", feedback="Approved for 1 month"
        )
        self.assertEqual(approved["status"], StateStatus.APPROVED.value)
        self.assertEqual(self.store.get_request(rec_app["request_id"])["status"], StateStatus.APPROVED.value)

    def test_lsa_clarification_resets_review_and_persists_clarification_row(self) -> None:
        rec = self._move_to_awaiting_approval("CUST-CLAR", "payment_date_change")
        req_id = rec["request_id"]
        clar_rec = record_lsa_review(
            self.store,
            req_id,
            "lsa-01",
            action="clarify",
            clarification_prompt="Please provide your requested new due date.",
            missing_fields=["requested_new_date"],
        )
        self.assertEqual(clar_rec["status"], StateStatus.AWAITING_INFO.value)
        self.assertFalse(clar_rec["lsa_review_completed"])
        answered = self.store.answer_clarification(req_id, {"requested_new_date": "2026-06-25"})
        self.assertIsNotNone(answered)
        self.assertEqual(answered["status"], "answered")

    def test_rm_separation_of_duty_enforced_in_approval_tool(self) -> None:
        rec = self._move_to_awaiting_approval("CUST-SOD", "loan_modification")
        req_id = rec["request_id"]
        reviewed = record_lsa_review(self.store, req_id, "emp-dual-01", notes="LSA check complete")
        self.assertEqual(reviewed["review_stage"], ReviewStage.PENDING_RM_DECISION.value)

        # Same employee holding RM role cannot approve or reject their own LSA review
        with self.assertRaises(AuthorizationActionError):
            submit_rm_decision(
                self.store, req_id, "emp-dual-01", decision="approve", feedback="Self approval attempt"
            )
        with self.assertRaises(AuthorizationActionError):
            submit_rm_decision(
                self.store, req_id, " EMP-DUAL-01 ", decision="reject", feedback="Self rejection attempt"
            )

        # A distinct Relationship Manager succeeds
        approved = submit_rm_decision(
            self.store, req_id, "rm-distinct-02", decision="approve", feedback="Independent RM approval"
        )
        self.assertEqual(approved["status"], StateStatus.APPROVED.value)


if __name__ == "__main__":
    unittest.main(verbosity=2)
