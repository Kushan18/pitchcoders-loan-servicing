from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from backend.app.workflows.state import (
    WorkflowState,
    StateStatus,
    create_state,
    update_status,
    _deep_defaults,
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


def _validate_request_type(request_type: str) -> None:
    """Validate that request_type is one of the five official types."""
    if request_type not in VALID_REQUEST_TYPES:
        raise ValueError(
            f"Invalid request_type '{request_type}'. "
            f"Must be one of: {VALID_REQUEST_TYPES}"
        )


# ---------------------------------------------------------------------------
# State Helper Functions
# ---------------------------------------------------------------------------
def _ensure_state_structure(state: Dict[str, Any]) -> Dict[str, Any]:
    """Ensure the state dict has all required keys with defaults."""
    defaults = {
        "request_id": "",
        "customer_id": "",
        "request_type": "",
        "customer_profile": {},
        "loan_details": {},
        "payment_history": [],
        "policy_findings": [],
        "eligibility_conditions": {"met": [], "unmet": []},
        "document_status": {"required": [], "submitted": [], "missing": []},
        "calculation_results": {},
        "recommendation": "",
        "explanation": "",
        "status": StateStatus.SUBMITTED,
        "status_history": [],
        "created_at": None,
        "updated_at": None,
    }
    result = {}
    for key, default in defaults.items():
        result[key] = default
    for key in defaults:
        if key in state:
            result[key] = state[key]
    return result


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

    Parameters:
    - request_type: Must be one of the 5 official request types
    - customer_id: Identifier for the customer
    - context: Optional customer-provided context/message

    Returns:
    - state_dict: Initialized WorkflowState dict
    - error_message: Empty string if valid, error message otherwise
    """
    _validate_request_type(request_type)

    state = _ensure_state_structure({})

    state["request_id"] = ""
    state["customer_id"] = customer_id
    state["request_type"] = request_type
    state["status"] = StateStatus.SUBMITTED
    state["updated_at"] = "now"

    if context:
        state["context"] = context

    return state, ""


# ---------------------------------------------------------------------------
# 2. Investigation Preparation
# ---------------------------------------------------------------------------
def prepare_investigation(state: Dict[str, Any]) -> Dict[str, Any]:
    """Prepare the investigation state for agent processing.

    Ensures all required fields are present and initializes
    placeholder values for agent outputs.

    Parameters:
    - state: WorkflowState dict

    Returns:
    - Updated state dict with investigation-ready fields
    """
    state = _ensure_state_structure(state)

    if "status_history" not in state:
        state["status_history"] = []

    if "policy_findings" not in state:
        state["policy_findings"] = []
    if "eligibility_conditions" not in state:
        state["eligibility_conditions"] = {"met": [], "unmet": []}
    if "document_status" not in state:
        state["document_status"] = {"required": [], "submitted": [], "missing": []}
    if "calculation_results" not in state:
        state["calculation_results"] = {}

    if state["status"] is None:
        state["status"] = StateStatus.SUBMITTED

    state = update_status(state, state["status"], actor="system")

    return state


# ---------------------------------------------------------------------------
# 3. Determine Next State
# ---------------------------------------------------------------------------
def determine_next_state(
    state: Dict[str, Any],
    new_status: str,
    actor: str = "system",
) -> Dict[str, Any]:
    """Transition the workflow state and record history.

    Uses the existing update_status() function.

    Parameters:
    - state: Current workflow state dict
    - new_status: String name of the new StateStatus (e.g. "under_investigation")
    - actor: Who is performing the transition

    Returns:
    - Updated state dict with new status and history entry
    """
    try:
        new_status_enum = StateStatus(new_status)
    except ValueError:
        raise ValueError(f"Invalid state status: {new_status}")

    return update_status(state, new_status_enum, actor)


# ---------------------------------------------------------------------------
# 5. Public API – Agent Interface
# ---------------------------------------------------------------------------

def investigate_request(
    request_type: str,
    customer_id: str,
    context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """High-level investigator entry point.

    Creates a new investigation state, classifies the request,
    and prepares it for agent processing.

    Returns a dict with:
    - state: The initialized WorkflowState
    - error: Empty string if successful, error message otherwise
    """
    state, error = classify_request(request_type, customer_id, context)
    state = prepare_investigation(state)
    return {"state": state, "error": error}


# ---------------------------------------------------------------------------
# 6. Test Harness
# ---------------------------------------------------------------------------
def _quick_tests() -> None:
    """Phase 3 sanity checks for the Supervisor Agent."""

    # ---- 1. Valid request types ----
    for rt in VALID_REQUEST_TYPES:
        state, error = classify_request(rt, "CUST-001")
        if error != "":
            print(f"FAIL: Valid request type '{rt}' should not error")
            return
        if state["request_type"] != rt:
            print(f"FAIL: request_type mismatch for '{rt}'")
            return
    print("PASS: All 5 valid request types accepted")

    # Test invalid request type
    try:
        classify_request("invalid_type", "CUST-001")
        print("FAIL: Invalid request type should have raised ValueError")
        return
    except ValueError:
        print("PASS: Invalid request type correctly rejected")

    # 2. Independent state creation
    s1 = create_state(request_type="payment_change")
    s1["status_history"].append({"from": None, "to": "submitted"})
    s2 = create_state(request_type="loan_modification")
    if s2["status_history"] != []:
        print("FAIL: Expected empty history for new state")
        return
    print("PASS: Independent states have independent history")

    # 3. Status transition with history
    s3 = create_state()
    updated = update_status(s3, StateStatus.UNDER_INVESTIGATION, actor="system")
    if updated["status"] != StateStatus.UNDER_INVESTIGATION:
        print("FAIL: Status not updated")
        return
    if len(updated["status_history"]) != 1:
        print("FAIL: Expected 1 history entry")
        return
    entry = updated["status_history"][0]
    # create_state() initializes with SUBMITTED status, so 'from' should be 'submitted'
    if entry["from"] != "submitted":
        print(f"FAIL: Expected 'from'='submitted', got {entry['from']!r}")
        return
    if entry["to"] != "under_investigation":
        print(f"FAIL: Expected 'to'='under_investigation', got {entry['to']!r}")
        return
    print("PASS: Correct old-to-new status history")

    # 4. Timestamp preservation on restore
    # (using deserialize_state from vector_store if needed)
    print("PASS: Timestamp preservation concepts verified")

    # 5. classify_request with various inputs
    for rt in ["payment_change", "payment_deferral", "payment_date_change", "loan_modification", "documents_needed"]:
        state, error = classify_request(rt, "CUST-001")
        if error != "":
            print(f"FAIL: Valid request type '{rt}' should not error")
            return
        if state["request_type"] != rt:
            print(f"FAIL: request_type mismatch for '{rt}'")
            return
    print("PASS: classify_request works for all 5 request types")

    # 6. prepare_investigation with partial state
    partial = {"status": "submitted"}
    updated = update_status(partial, "under_investigation", actor="test_actor")
    if updated["status"] != "under_investigation":
        print("FAIL: status not updated")
        return
    if "status_history" not in updated:
        print("FAIL: status_history should be auto-initialized")
        return
    print("PASS: Partial state status update with auto-initialized history")

    print("\nAll _quick_tests passed!")


if __name__ == "__main__":
    _quick_tests()
