from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, TypedDict, Union


class StateStatus(str, Enum):
    """Workflow state enumeration for the five customer request types."""
    SUBMITTED = "submitted"
    UNDER_INVESTIGATION = "under_investigation"
    AWAITING_INFO = "awaiting_info"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    RESOLVED = "resolved"


# ---------------------------------------------------------------------------
# LangGraph‑compatible state type: TypedDict
# ---------------------------------------------------------------------------
class WorkflowState(TypedDict, total=False):
    """TypedDict state schema for the LangGraph StateGraph.

    This is the actual state type that StateGraph will use.  All four agents
    (Supervisor, Account Investigator, Policy Agent, Eligibility & Document
    Agent) will read and write fields that match these keys.  The dict‑based
    design means LangGraph can persist and restore state naturally.

    Every field is optional (total=False) because Phase 1 only needs the
    skeleton; individual agents may provide only the fields they need.
    """
    request_id: str
    customer_id: str
    request_type: str
    customer_profile: Dict[str, Any]
    loan_details: Dict[str, Any]
    payment_history: List[Dict[str, Any]]
    policy_findings: List[Dict[str, Any]]
    eligibility_conditions: Dict[str, List[str]]
    document_status: Dict[str, List[str]]
    calculation_results: Dict[str, Any]
    recommendation: str
    explanation: str
    status: StateStatus
    status_history: List[Dict[str, Any]]
    created_at: Optional[datetime]
    updated_at: Optional[datetime]


# ---------------------------------------------------------------------------
# Helpers: independent state instances + status transitions
# ---------------------------------------------------------------------------
def _deep_defaults() -> Dict[str, Any]:
    """Return a fresh deep‑copy‑safe default dict for WorkflowState.

    Using ``deepcopy`` on every call guarantees that nested structures
    (lists, dicts) are never shared between different state instances.
    """
    return {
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


def create_state(**overrides: Any) -> Dict[str, Any]:
    """Create a new WorkflowState dict with independent nested structures.

    Usage:
        s = create_state(request_type="payment_change")
        s["status"] = StateStatus.UNDER_INVESTIGATION

    The returned plain dict is LangGraph‑compatible and can be passed to
    StateGraph.add_edge(), StateGraph.compile(), etc.

    Override values that are themselves dicts or lists are deep‑copied so
    that caller‑provided mutable references cannot be shared between states.
    """
    state: Dict[str, Any] = deepcopy(_deep_defaults())
    for key, val in overrides.items():
        if key in state:
            # deep‑copy mutable overrides to prevent shared references
            state[key] = deepcopy(val) if isinstance(val, (dict, list)) else val
        else:
            state[key] = val
    return state


def update_status(
    state: Dict[str, Any],
    new_status: Union[StateStatus, str],
    actor: str = "system",
) -> Dict[str, Any]:
    """Transition the workflow state's ``status`` field and record history.

    Corrections applied per review:
    1. Capture the PREVIOUS status before overwriting.
    2. Record both old (``from``) and new (``to``) status in history.
    3. Accept ``new_status`` as ``StateStatus`` enum or string.
    4. Safely initialize ``status_history`` if it is missing (LangGraph may
       receive partial state dictionaries with ``total=False``).
    """
    # Ensure status_history exists ( LangGraph partial state safety )
    if "status_history" not in state:
        state["status_history"] = []

    # normalise new_status
    if isinstance(new_status, str):
        try:
            new_enum = StateStatus(new_status)
        except ValueError:
            raise ValueError(f"Invalid state status string: {new_status!r}")
    elif isinstance(new_status, StateStatus):
        new_enum = new_status
    else:
        raise TypeError("new_status must be StateStatus enum or string")

    # capture previous status BEFORE changing it
    previous_status: Union[StateStatus, str, None] = state.get("status")
    if isinstance(previous_status, StateStatus):
        previous_str = previous_status.value
    elif isinstance(previous_status, str):
        previous_str = previous_status
    else:
        previous_str = None

    # update status and timestamp
    state["status"] = new_enum
    now = datetime.now(timezone.utc)
    state["updated_at"] = now

    # record history entry: old -> new
    state["status_history"].append(
        {
            "from": previous_str,
            "to": new_enum.value,
            "actor": actor,
            "timestamp": now,
        }
    )

    return state


def serialize_state(state: Dict[str, Any]) -> dict:
    """Return a plain dict ready for LangGraph checkpoint / workflow storage.

    Important: ChromaDB is our policy‑retrieval vector database.  Workflow
    checkpoint persistence is a separate concern that will be addressed in a
    later phase.  This function simply returns the state dict as‑is so that
    LangGraph can checkpoint it if desired; it does NOT write to ChromaDB.
    """
    return dict(state)


def deserialize_state(data: dict) -> Dict[str, Any]:
    """Restore a WorkflowState from a saved dictionary (e.g. after LangGraph
    checkpoint retrieval).

    Key behaviour:
    - ``created_at`` and ``updated_at`` are preserved exactly as they appear
      in *data*.  If they are missing or ``None`` they remain ``None``.
    - ``status`` values that are strings are normalised to ``StateStatus`` enum.
    - All other fields are copied using ``deepcopy`` to avoid mutable
      reference sharing with the original input dictionary.
    """
    state: Dict[str, Any] = deepcopy(_deep_defaults())

    for key, val in data.items():
        if key == "created_at":
            if val is not None:
                state["created_at"] = val
        elif key == "updated_at":
            if val is not None:
                state["updated_at"] = val
        elif key == "status":
            if isinstance(val, str):
                try:
                    state["status"] = StateStatus(val)
                except ValueError:
                    state["status"] = StateStatus.SUBMITTED
            else:
                state["status"] = val
        else:
            # deep‑copy mutable fields to avoid sharing with original input
            state[key] = deepcopy(val) if isinstance(val, (dict, list)) else val

    return state


# -------------------------------------------------------------------------
# Minimal test harness – execute with the project's Python environment:
#
#   cd c:\Users\kusha\Desktop\Virtusa-Jatayu
#   python -c "
#   from backend.app.workflows.state import *
#   ...tests...
#   "
# -------------------------------------------------------------------------
def _quick_tests() -> None:
    """Phase 1 sanity checks for state management.

    Tests run using the project's active virtual environment (no extra
    packages required beyond what is already installed: fastapi, langgraph,
    chromadb, pydantic, pandas).

    1. Default state creation.
    2. Independent default and override dictionaries.
    3. Status transitions and history.
    4. Timestamp preservation.
    5. Partial state status updates.
    4. LangGraph compilation and invocation.
    """

    # ---- 1. Default state via create_state() ----
    s = create_state()
    assert s["status"] == StateStatus.SUBMITTED, f"Expected SUBMITTED, got {s['status']!r}"
    assert s["request_id"] == "", f"Expected empty request_id, got {s['request_id']!r}"
    assert s["status_history"] == [], f"Expected empty history, got {s['status_history']!r}"
    print("PASS: create_state() default values")

    # ---- 2. Independent nested structures ----
    s1 = create_state(request_type="payment_change")
    s1["status_history"].append({"from": None, "to": "submitted"})
    s2 = create_state(request_type="loan_modification")
    assert s2["status_history"] == [], f"Expected empty history for new state, got {s2['status_history']!r}"
    # Also verify policy_findings lists are independent
    assert s2["policy_findings"] == [], f"Expected empty policy_findings, got {s2['policy_findings']!r}"
    print("PASS: Independent nested structures (history & policy_findings not shared)")

    # ---- 3. Status transition with history ----
    s3 = create_state()
    updated = update_status(s3, StateStatus.UNDER_INVESTIGATION, actor="system")
    assert updated["status"] == StateStatus.UNDER_INVESTIGATION, f"Expected UNDER_INVESTIGATION, got {updated['status']!r}"
    assert len(updated["status_history"]) == 1, f"Expected 1 history entry, got {len(updated['status_history'])}"
    entry = updated["status_history"][0]
    assert entry["from"] == "submitted", f"Expected 'from'='submitted', got {entry['from']!r}"
    assert entry["to"] == "under_investigation", f"Expected 'to'='under_investigation', got {entry['to']!r}"
    # Also verify transition when no prior status exists
    no_prior = update_status({}, StateStatus.SUBMITTED, actor="system")
    assert no_prior["status_history"][0]["from"] is None, "Expected 'from'=None when prior status absent"
    print("PASS: Status transition with correct history")

    # ---- 4. Timestamp preservation on restore ----
    original = create_state()
    original["created_at"] = "2025-06-15T12:00:00Z"
    original["updated_at"] = "2025-06-15T12:00:00Z"
    restored = deserialize_state(original)
    assert restored["created_at"] == "2025-06-15T12:00:00Z", f"created_at not preserved: {restored['created_at']!r}"
    assert restored["updated_at"] == "2025-06-15T12:00:00Z", f"updated_at not preserved: {restored['updated_at']!r}"
    print("PASS: Timestamp preservation on restoration")

    # ---- 5. Partial state status update (status_history auto-initialized) ----
    partial: Dict[str, Any] = {"status": StateStatus.SUBMITTED}  # only status, no history
    updated_partial = update_status(partial, StateStatus.UNDER_INVESTIGATION, actor="test_actor")
    assert updated_partial["status"] == StateStatus.UNDER_INVESTIGATION
    assert "status_history" in updated_partial, "status_history should be auto-initialized"
    assert len(updated_partial["status_history"]) == 1, f"Expected 1 history entry, got {len(updated_partial['status_history'])}"
    print("PASS: Partial state status update with auto-initialized history")

    # ---- 6. LangGraph StateGraph compilation & invocation ----
    from langgraph.graph import StateGraph, START, END

    # Build a minimal graph using our TypedDict state
    graph = StateGraph(WorkflowState)

    def pass_through(state: WorkflowState) -> WorkflowState:
        """Identity node – returns the state unchanged."""
        return state

    graph.add_node("pass_through", pass_through)
    graph.add_edge(START, "pass_through")
    graph.add_edge("pass_through", END)

    compiled = graph.compile()
    print("PASS: LangGraph StateGraph compiled successfully")

    # Invoke the compiled graph with a plain dict conforming to WorkflowState
    initial: WorkflowState = {
        "request_id": "test-001",
        "request_type": "payment_change",
        "status": StateStatus.SUBMITTED,
    }
    result = compiled.invoke(initial)
    assert result is not None, "compiled graph.invoke returned None"
    assert result["request_id"] == "test-001", f"Expected request_id 'test-001', got {result['request_id']!r}"
    assert result["status"] == StateStatus.SUBMITTED, f"Expected SUBMITTED, got {result['status']!r}"
    print("PASS: LangGraph StateGraph invoked; result['request_id'] accessible")

    print("\nAll _quick_tests passed!")


# Run the test suite when this module is executed directly
if __name__ == "__main__":
    _quick_tests()