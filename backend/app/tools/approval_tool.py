from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from backend.app.workflows.persistence import ConcurrencyConflictError, WorkflowStore
from backend.app.workflows.state import ReviewStage, StateStatus, update_status

ALLOWED_LSA_ACTIONS = {"complete_review", "clarify", "escalate"}
ALLOWED_RM_DECISIONS = {"approve", "reject", "escalate", "clarify"}


class ApprovalError(Exception):
    """Base error for employee review and decision operations."""


class AuthorizationActionError(ApprovalError):
    """Raised when an actor lacks permission for the requested review/decision action."""


class ReviewPrerequisiteError(ApprovalError):
    """Raised when RM final decision is attempted before mandatory LSA review."""


class InvalidApprovalActionError(ApprovalError):
    """Raised when an invalid action, missing feedback, or wrong workflow status occurs."""


def validate_rm_separation_of_duty(lsa_review: Any, manager_id: str) -> None:
    """Ensure RM final approval/rejection is performed by a different employee than LSA review."""
    if not isinstance(lsa_review, dict) or not lsa_review.get("completed"):
        raise ReviewPrerequisiteError(
            "Mandatory Loan Servicing Agent review must be completed before Relationship Manager approval or rejection."
        )
    lsa_reviewer_id = lsa_review.get("reviewer_id")
    if not isinstance(lsa_reviewer_id, str) or not lsa_reviewer_id.strip():
        raise ReviewPrerequisiteError(
            "Completed Loan Servicing Agent review is missing reviewer identity for separation-of-duty verification."
        )
    clean_manager_id = manager_id.strip() if isinstance(manager_id, str) else ""
    if not clean_manager_id:
        raise InvalidApprovalActionError("manager_id is required")
    if lsa_reviewer_id.strip().lower() == clean_manager_id.lower():
        raise AuthorizationActionError(
            "Separation of duty violation: the Relationship Manager making the final decision "
            "must not be the same employee who performed the Loan Servicing Agent review."
        )


def get_employee_queue(
    store: WorkflowStore,
    include_awaiting_info: bool = True,
) -> List[Dict[str, Any]]:
    """Return requests pending employee attention (awaiting_approval / awaiting_info)."""
    queue = store.list_requests(status=StateStatus.AWAITING_APPROVAL.value)
    if include_awaiting_info:
        queue.extend(store.list_requests(status=StateStatus.AWAITING_INFO.value))
    return sorted(queue, key=lambda r: r["created_at"])


def record_lsa_review(
    store: WorkflowStore,
    request_id: str,
    reviewer_id: str,
    reviewer_role: str = "loan_servicing_agent",
    action: str = "complete_review",
    notes: str = "",
    clarification_prompt: Optional[str] = None,
    missing_fields: Optional[List[str]] = None,
    expected_version: Optional[int] = None,
) -> Dict[str, Any]:
    """Record mandatory Loan Servicing Agent (LSA) review prior to RM decision."""
    if reviewer_role != "loan_servicing_agent":
        raise AuthorizationActionError(
            f"Role '{reviewer_role}' cannot perform Loan Servicing Agent review"
        )
    if not isinstance(reviewer_id, str) or not reviewer_id.strip():
        raise InvalidApprovalActionError("reviewer_id is required")
    if action not in ALLOWED_LSA_ACTIONS:
        raise InvalidApprovalActionError(
            f"Invalid LSA action '{action}'. Must be one of: {sorted(ALLOWED_LSA_ACTIONS)}"
        )

    record = store.get_request(request_id)
    if expected_version is not None and record["version"] != expected_version:
        raise ConcurrencyConflictError(
            f"Concurrent modification detected for request {request_id} "
            f"(expected version {expected_version}, got {record['version']})"
        )
    if record["status"] != StateStatus.AWAITING_APPROVAL.value:
        raise InvalidApprovalActionError(
            f"LSA review requires status '{StateStatus.AWAITING_APPROVAL.value}', got '{record['status']}'"
        )

    version_to_use = record["version"] if expected_version is None else expected_version
    state = dict(record["state"])
    now_iso = datetime.now(timezone.utc).isoformat()
    clean_notes = notes.strip() if isinstance(notes, str) else ""

    if action == "complete_review":
        state["lsa_review"] = {
            "completed": True,
            "reviewer_id": reviewer_id.strip(),
            "action": "complete_review",
            "notes": clean_notes,
            "reviewed_at": now_iso,
        }
        state["review_stage"] = ReviewStage.PENDING_RM_DECISION.value
        audit_ev = {
            "event_type": "employee_review",
            "actor_id": reviewer_id.strip(),
            "actor_role": reviewer_role,
            "from_status": StateStatus.AWAITING_APPROVAL.value,
            "to_status": StateStatus.AWAITING_APPROVAL.value,
            "summary": "Loan Servicing Agent completed investigation review; forwarded for Relationship Manager decision.",
            "payload": {"action": "complete_review", "notes": clean_notes},
        }
        return store.update_request_cas(
            request_id=request_id,
            expected_version=version_to_use,
            new_state=state,
            expected_status=StateStatus.AWAITING_APPROVAL.value,
            audit_events=[audit_ev],
        )

    if action == "escalate":
        if not clean_notes:
            raise InvalidApprovalActionError("Escalation reason notes are required")
        state["lsa_review"] = {
            "completed": True,
            "reviewer_id": reviewer_id.strip(),
            "action": "escalate",
            "notes": clean_notes,
            "reviewed_at": now_iso,
        }
        state["escalation_required"] = True
        state["review_stage"] = ReviewStage.PENDING_RM_DECISION.value
        audit_ev = {
            "event_type": "escalation",
            "actor_id": reviewer_id.strip(),
            "actor_role": reviewer_role,
            "from_status": StateStatus.AWAITING_APPROVAL.value,
            "to_status": StateStatus.AWAITING_APPROVAL.value,
            "summary": f"LSA escalated case to Relationship Manager: {clean_notes}",
            "payload": {"action": "escalate", "notes": clean_notes},
        }
        return store.update_request_cas(
            request_id=request_id,
            expected_version=version_to_use,
            new_state=state,
            expected_status=StateStatus.AWAITING_APPROVAL.value,
            audit_events=[audit_ev],
        )

    # action == "clarify"
    prompt = (clarification_prompt or clean_notes).strip()
    if not prompt:
        raise InvalidApprovalActionError("clarification_prompt is required when requesting clarification")

    state["lsa_review"] = None
    state["review_stage"] = ReviewStage.NOT_STARTED.value
    state["clarification_prompt"] = prompt
    update_status(state, StateStatus.AWAITING_INFO, actor=reviewer_id.strip())
    audit_ev = {
        "event_type": "clarification_requested",
        "actor_id": reviewer_id.strip(),
        "actor_role": reviewer_role,
        "from_status": StateStatus.AWAITING_APPROVAL.value,
        "to_status": StateStatus.AWAITING_INFO.value,
        "summary": f"LSA requested customer clarification: {prompt}",
        "payload": {"prompt": prompt, "missing_fields": missing_fields or []},
    }
    updated = store.update_request_cas(
        request_id=request_id,
        expected_version=version_to_use,
        new_state=state,
        expected_status=StateStatus.AWAITING_APPROVAL.value,
        audit_events=[audit_ev],
    )
    store.create_clarification(
        request_id=request_id,
        requested_by=reviewer_id.strip(),
        requested_role=reviewer_role,
        prompt=prompt,
        missing_fields=missing_fields,
    )
    store.record_notification(
        request_id=request_id,
        customer_id=record["customer_id"],
        status_at_notification=StateStatus.AWAITING_INFO.value,
        message=f"Clarification requested: {prompt}",
    )
    return updated


def submit_rm_decision(
    store: WorkflowStore,
    request_id: str,
    manager_id: str,
    manager_role: str = "relationship_manager",
    decision: str = "approve",
    feedback: str = "",
    clarification_prompt: Optional[str] = None,
    missing_fields: Optional[List[str]] = None,
    expected_version: Optional[int] = None,
) -> Dict[str, Any]:
    """Execute Relationship Manager final decision after mandatory LSA review."""
    if manager_role != "relationship_manager":
        raise AuthorizationActionError(
            f"Role '{manager_role}' is not authorized to perform Relationship Manager decisions"
        )
    if not isinstance(manager_id, str) or not manager_id.strip():
        raise InvalidApprovalActionError("manager_id is required")
    if decision not in ALLOWED_RM_DECISIONS:
        raise InvalidApprovalActionError(
            f"Invalid RM decision '{decision}'. Must be one of: {sorted(ALLOWED_RM_DECISIONS)}"
        )

    record = store.get_request(request_id)
    if expected_version is not None and record["version"] != expected_version:
        raise ConcurrencyConflictError(
            f"Concurrent modification detected for request {request_id} "
            f"(expected version {expected_version}, got {record['version']})"
        )
    if record["status"] != StateStatus.AWAITING_APPROVAL.value:
        raise InvalidApprovalActionError(
            f"RM decision requires status '{StateStatus.AWAITING_APPROVAL.value}', got '{record['status']}'"
        )

    if decision in ("approve", "reject"):
        if not record["lsa_review_completed"] or record["review_stage"] != ReviewStage.PENDING_RM_DECISION.value:
            raise ReviewPrerequisiteError(
                "Mandatory Loan Servicing Agent review must be completed before Relationship Manager approval or rejection."
            )
        validate_rm_separation_of_duty(record["state"].get("lsa_review"), manager_id)

    version_to_use = record["version"] if expected_version is None else expected_version
    state = dict(record["state"])
    now_iso = datetime.now(timezone.utc).isoformat()
    clean_feedback = feedback.strip() if isinstance(feedback, str) else ""

    if decision == "reject":
        if not clean_feedback:
            raise InvalidApprovalActionError("Rejection feedback is required")
        state["decision"] = "rejected"
        state["feedback"] = clean_feedback
        state["decided_by"] = manager_id.strip()
        state["decided_at"] = now_iso
        state["review_stage"] = ReviewStage.DECIDED.value
        update_status(state, StateStatus.REJECTED, actor=manager_id.strip())
        audit_ev = {
            "event_type": "employee_decision",
            "actor_id": manager_id.strip(),
            "actor_role": manager_role,
            "from_status": StateStatus.AWAITING_APPROVAL.value,
            "to_status": StateStatus.REJECTED.value,
            "summary": f"Relationship Manager rejected request: {clean_feedback}",
            "payload": {
                "decision": "rejected",
                "feedback": clean_feedback,
                "recommendation_at_review": state.get("recommendation", ""),
                "eligibility_status": state.get("eligibility_status"),
            },
        }
        updated = store.update_request_cas(
            request_id=request_id,
            expected_version=version_to_use,
            new_state=state,
            expected_status=StateStatus.AWAITING_APPROVAL.value,
            audit_events=[audit_ev],
        )
        store.record_notification(
            request_id=request_id,
            customer_id=record["customer_id"],
            status_at_notification=StateStatus.REJECTED.value,
            message=f"Request rejected. Reason: {clean_feedback}",
        )
        return updated

    if decision == "approve":
        state["decision"] = "approved"
        state["feedback"] = clean_feedback
        state["decided_by"] = manager_id.strip()
        state["decided_at"] = now_iso
        state["review_stage"] = ReviewStage.DECIDED.value
        update_status(state, StateStatus.APPROVED, actor=manager_id.strip())
        audit_ev = {
            "event_type": "employee_decision",
            "actor_id": manager_id.strip(),
            "actor_role": manager_role,
            "from_status": StateStatus.AWAITING_APPROVAL.value,
            "to_status": StateStatus.APPROVED.value,
            "summary": "Relationship Manager approved request.",
            "payload": {
                "decision": "approved",
                "feedback": clean_feedback,
                "recommendation_at_review": state.get("recommendation", ""),
                "eligibility_status": state.get("eligibility_status"),
            },
        }
        updated = store.update_request_cas(
            request_id=request_id,
            expected_version=version_to_use,
            new_state=state,
            expected_status=StateStatus.AWAITING_APPROVAL.value,
            audit_events=[audit_ev],
        )
        store.record_notification(
            request_id=request_id,
            customer_id=record["customer_id"],
            status_at_notification=StateStatus.APPROVED.value,
            message="Your loan servicing request has been approved.",
        )
        return updated

    if decision == "escalate":
        if not clean_feedback:
            raise InvalidApprovalActionError("Escalation reason is required in feedback")
        state["escalation_required"] = True
        audit_ev = {
            "event_type": "escalation",
            "actor_id": manager_id.strip(),
            "actor_role": manager_role,
            "from_status": StateStatus.AWAITING_APPROVAL.value,
            "to_status": StateStatus.AWAITING_APPROVAL.value,
            "summary": f"Relationship Manager escalated case: {clean_feedback}",
            "payload": {"decision": "escalate", "feedback": clean_feedback},
        }
        return store.update_request_cas(
            request_id=request_id,
            expected_version=version_to_use,
            new_state=state,
            expected_status=StateStatus.AWAITING_APPROVAL.value,
            audit_events=[audit_ev],
        )

    # decision == "clarify"
    prompt = (clarification_prompt or clean_feedback).strip()
    if not prompt:
        raise InvalidApprovalActionError("clarification_prompt is required when requesting clarification")

    state["lsa_review"] = None
    state["review_stage"] = ReviewStage.NOT_STARTED.value
    state["clarification_prompt"] = prompt
    update_status(state, StateStatus.AWAITING_INFO, actor=manager_id.strip())
    audit_ev = {
        "event_type": "clarification_requested",
        "actor_id": manager_id.strip(),
        "actor_role": manager_role,
        "from_status": StateStatus.AWAITING_APPROVAL.value,
        "to_status": StateStatus.AWAITING_INFO.value,
        "summary": f"Relationship Manager requested customer clarification: {prompt}",
        "payload": {"prompt": prompt, "missing_fields": missing_fields or []},
    }
    updated = store.update_request_cas(
        request_id=request_id,
        expected_version=version_to_use,
        new_state=state,
        expected_status=StateStatus.AWAITING_APPROVAL.value,
        audit_events=[audit_ev],
    )
    store.create_clarification(
        request_id=request_id,
        requested_by=manager_id.strip(),
        requested_role=manager_role,
        prompt=prompt,
        missing_fields=missing_fields,
    )
    store.record_notification(
        request_id=request_id,
        customer_id=record["customer_id"],
        status_at_notification=StateStatus.AWAITING_INFO.value,
        message=f"Clarification requested: {prompt}",
    )
    return updated
