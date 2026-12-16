from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from backend.app.workflows.state import (
    StateStatus,
    WorkflowState,
    create_state,
    update_status,
)


# ---------------------------------------------------------------------------
# Request Type Validation
# ---------------------------------------------------------------------------
VALID_REQUEST_TYPES = [
    "payment_change",
    "payment_deferral",
    "payment_date_change",
    "loan_modification",
    "documents_needed",
]

LOAN_CONTEXT_REQUEST_TYPES = {
    "payment_change",
    "payment_deferral",
    "payment_date_change",
    "loan_modification",
}


def _validate_request_type(request_type: str) -> None:
    """Validate that request_type is one of the five official types."""
    if not isinstance(request_type, str) or request_type not in VALID_REQUEST_TYPES:
        raise ValueError(
            f"Invalid request_type '{request_type}'. "
            f"Must be one of: {VALID_REQUEST_TYPES}"
        )


def _identify_missing_inputs(
    request_type: str,
    customer_id: Optional[str],
    context: Optional[Dict[str, Any]] = None,
    state: Optional[Dict[str, Any]] = None,
) -> List[str]:
    """Identify missing customer or loan information at intake without inventing data."""
    missing: List[str] = []
    if not isinstance(customer_id, str) or not customer_id.strip():
        missing.append("customer_id: required customer identifier is missing")

    loan_id = None
    if isinstance(context, dict):
        loan_id = context.get("loan_id")
    if not loan_id and isinstance(state, dict):
        loan_details = state.get("loan_details")
        if isinstance(loan_details, dict):
            loan_id = loan_details.get("loan_id")

    if request_type in LOAN_CONTEXT_REQUEST_TYPES and (not isinstance(loan_id, str) or not loan_id.strip()):
        missing.append("loan_id: loan identifier not provided in request context")

    return missing


# ---------------------------------------------------------------------------
# State Helper Functions
# ---------------------------------------------------------------------------
def _ensure_state_structure(state: Dict[str, Any]) -> Dict[str, Any]:
    """Ensure the state dict has all required WorkflowState keys using create_state()."""
    if not isinstance(state, dict):
        return create_state()
    return create_state(**state)


# ---------------------------------------------------------------------------
# 1. Request Classification
# ---------------------------------------------------------------------------
def classify_request(
    request_type: str,
    customer_id: str,
    context: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], str]:
    """Classify and validate a customer request.

    Returns a tuple of (state_dict, error_message).
    Error message is empty if validation passes.
    """
    _validate_request_type(request_type)

    now = datetime.now(timezone.utc)
    clean_customer_id = customer_id.strip() if isinstance(customer_id, str) else ""
    missing_info = _identify_missing_inputs(request_type, clean_customer_id, context=context)

    state_kwargs: Dict[str, Any] = {
        "request_id": "",
        "customer_id": clean_customer_id,
        "request_type": request_type,
        "status": StateStatus.SUBMITTED,
        "created_at": now,
        "updated_at": now,
        "missing_information": missing_info,
    }
    if context is not None:
        state_kwargs["context"] = context

    state = create_state(**state_kwargs)
    error_message = "" if clean_customer_id else "customer_id is required"
    return state, error_message


# ---------------------------------------------------------------------------
# 2. Investigation Preparation
# ---------------------------------------------------------------------------
def prepare_investigation(state: Dict[str, Any]) -> Dict[str, Any]:
    """Prepare the investigation state for agent processing without duplicate transitions."""
    prepared = _ensure_state_structure(state)

    request_type = prepared.get("request_type", "")
    if request_type:
        _validate_request_type(request_type)

    missing_info = _identify_missing_inputs(
        request_type=request_type,
        customer_id=prepared.get("customer_id"),
        context=prepared.get("context"),
        state=prepared,
    )
    existing_missing = prepared.get("missing_information") or []
    combined_missing = list(dict.fromkeys([*existing_missing, *missing_info]))
    prepared["missing_information"] = combined_missing

    current_status = prepared.get("status")
    current_val = current_status.value if isinstance(current_status, StateStatus) else current_status

    has_customer_id = bool(isinstance(prepared.get("customer_id"), str) and prepared["customer_id"].strip())
    target_status = StateStatus.UNDER_INVESTIGATION if has_customer_id else StateStatus.AWAITING_INFO

    # Transition only when leaving SUBMITTED (or None) — avoid duplicate same-status transitions
    if current_val in (None, StateStatus.SUBMITTED.value) and current_val != target_status.value:
        prepared = update_status(prepared, target_status, actor="supervisor")

    return prepared


# ---------------------------------------------------------------------------
# 3. Determine Next State
# ---------------------------------------------------------------------------
def determine_next_state(
    state: Dict[str, Any],
    new_status: str,
    actor: str = "system",
) -> Dict[str, Any]:
    """Transition the workflow state and record history via update_status()."""
    try:
        new_status_enum = StateStatus(new_status)
    except ValueError:
        raise ValueError(f"Invalid state status: {new_status}")

    current_status = state.get("status")
    current_val = current_status.value if isinstance(current_status, StateStatus) else current_status
    if current_val == new_status_enum.value:
        return state

    return update_status(state, new_status_enum, actor)


# ---------------------------------------------------------------------------
# 5. Public API – Agent Interface
# ---------------------------------------------------------------------------

def investigate_request(
    request_type: str,
    customer_id: str,
    context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """High-level intake entry point: classifies request and prepares investigation state."""
    state, error = classify_request(request_type, customer_id, context)
    state = prepare_investigation(state)
    return {"state": state, "error": error}


# ---------------------------------------------------------------------------
# 6. Test Harness
# ---------------------------------------------------------------------------
def _quick_tests() -> None:
    """Phase 3 sanity checks for the Supervisor Agent."""

    # 1. All 5 official request types classified correctly with datetime timestamps
    for rt in VALID_REQUEST_TYPES:
        state, error = classify_request(rt, "CUST-001", context={"loan_id": "LOAN-001"})
        assert error == "", f"Valid request type '{rt}' errored: {error}"
        assert state["request_type"] == rt
        assert isinstance(state["created_at"], datetime), f"created_at must be datetime, got {type(state['created_at'])}"
        assert isinstance(state["updated_at"], datetime), f"updated_at must be datetime, got {type(state['updated_at'])}"
        assert state["status"] == StateStatus.SUBMITTED
    print("PASS: All 5 valid request types classified with valid datetime timestamps")

    # 2. Invalid request type rejected
    try:
        classify_request("invalid_type", "CUST-001")
        raise AssertionError("Invalid request type should have raised ValueError")
    except ValueError:
        print("PASS: Invalid request type correctly rejected")

    # 3. Missing customer_id identified clearly and routed to AWAITING_INFO without duplicate transitions
    res_missing_cust = investigate_request("payment_change", "   ")
    assert res_missing_cust["error"] == "customer_id is required"
    s_missing = res_missing_cust["state"]
    assert s_missing["status"] == StateStatus.AWAITING_INFO
    assert any("customer_id" in item for item in s_missing["missing_information"])
    assert len(s_missing["status_history"]) == 1
    assert s_missing["status_history"][0]["from"] == "submitted"
    assert s_missing["status_history"][0]["to"] == "awaiting_info"
    print("PASS: Missing customer_id identified and transitioned cleanly")

    # 4. Missing loan_id identified clearly for loan-specific requests; no duplicate transitions on repeat prepare
    res_missing_loan = investigate_request("payment_deferral", "CUST-001")
    s_loan = res_missing_loan["state"]
    assert res_missing_loan["error"] == ""
    assert s_loan["status"] == StateStatus.UNDER_INVESTIGATION
    assert any("loan_id" in item for item in s_loan["missing_information"])
    assert len(s_loan["status_history"]) == 1
    s_loan_again = prepare_investigation(s_loan)
    assert len(s_loan_again["status_history"]) == 1, "Duplicate status transition occurred on repeat prepare_investigation"
    print("PASS: Missing loan_id flagged and no duplicate status transitions occur")

    # 5. determine_next_state avoids duplicate transitions and rejects invalid status
    s_next = determine_next_state(s_loan, "under_investigation", actor="supervisor")
    assert len(s_next["status_history"]) == 1
    try:
        determine_next_state(s_loan, "not_a_real_status")
        raise AssertionError("Invalid status should have raised ValueError")
    except ValueError:
        pass
    print("PASS: determine_next_state handles transitions and rejects invalid status")

    print("\nAll Supervisor _quick_tests passed!")


if __name__ == "__main__":
    _quick_tests()
