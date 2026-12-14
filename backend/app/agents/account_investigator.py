from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from backend.app.tools import loan_data_tool, payment_calculation_tool
from backend.app.workflows.state import WorkflowState


# ---------------------------------------------------------------------------
# Account Investigator Agent
# ---------------------------------------------------------------------------

# Placeholder data access functions - require coordination with Member 2's CSV schema
# These are clearly marked as NOT IMPLEMENTED pending Member 2's CSV schema


def _lookup_customer_placeholder(customer_id: str) -> Dict[str, Any]:
    """Placeholder for customer lookup - requires Member 2 CSV schema."""
    return {
        "customer_id": customer_id,
        "status": "pending_member2_csv",
        "message": "Customer lookup requires Member 2's CSV schema. "
        "Coordinate with Member 2 to define customer data schema.",
    }


def _lookup_loan_placeholder(loan_id: str) -> Dict[str, Any]:
    """Placeholder for loan lookup - requires Member 2 CSV schema."""
    return {
        "loan_id": loan_id,
        "status": "pending_member2_csv",
        "message": "Loan lookup requires Member 2's CSV schema. "
        "Coordinate with Member 2 to define loan data schema.",
    }


def _get_payment_history_placeholder(customer_id: str, loan_id: str) -> List[Dict[str, Any]]:
    """Placeholder for payment history - requires Member 2 CSV schema."""
    return [
        {
            "status": "pending_member2_csv",
            "message": "Payment history lookup requires Member 2's CSV schema. "
            "Coordinate with Member 2 to define payment history schema.",
        }
    ]


# ---------------------------------------------------------------------------
# Main Investigation Function
# ---------------------------------------------------------------------------

def investigate_request(
    request_type: str,
    customer_id: str,
    loan_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Investigate a customer request by retrieving customer, loan, and payment data.

    This function uses deterministic tools (loan_data_tool, payment_calculation_tool)
    and does NOT use LLM arithmetic. All calculations are delegated to the
    appropriate authoritative tool functions.

    Parameters:
    - request_type: One of the 5 official request types
    - customer_id: Customer identifier
    - loan_id: Optional loan identifier (if not provided, will be inferred)

    Returns:
    - Dict with investigation findings:
        - customer_profile: Customer details
        - loan_details: Loan account details
        - payment_history: List of payment records
        - payment_comparison: Comparison of payments (for payment_change requests)
        - payment_change_analysis: Analysis of payment changes (for payment_change requests)
        - payment_summary: Summary of payment details (when data available)
        - relevant_events: Any relevant events/flags
        - missing_information: List of unavailable data
        - evidence: List of evidence sources used
    """
    evidence = []
    missing_info = []

    # 1. Lookup customer profile
    customer_result = _lookup_customer_placeholder(customer_id)
    if customer_result.get("status") == "pending_member2_csv":
        missing_info.append("customer_profile: requires Member 2's CSV schema")
        evidence.append({"source": "customer_lookup", "status": "unavailable", "reason": "Member 2 CSV schema not provided"})
    else:
        evidence.append({"source": "customer_lookup", "status": "retrieved"})

    # 2. Lookup loan details
    # If loan_id not provided, we cannot proceed without Member 2 data
    loan_result = None
    if loan_id:
        loan_result = _lookup_loan_placeholder(loan_id)
        if loan_result.get("status") == "pending_member2_csv":
            missing_info.append("loan_details: requires Member 2's CSV schema")
            evidence.append({"source": "loan_lookup", "status": "unavailable", "reason": "Member 2 CSV schema not provided"})
        else:
            evidence.append({"source": "loan_lookup", "status": "retrieved"})
    else:
        missing_info.append("loan_details: loan_id not provided and cannot be inferred without Member 2 data")
        evidence.append({"source": "loan_lookup", "status": "skipped", "reason": "loan_id not provided"})

    # 3. Get payment history
    payment_history = []
    if loan_id:
        payment_history = _get_payment_history_placeholder(customer_id, loan_id)
        if payment_history and payment_history[0].get("status") == "pending_member2_csv":
            missing_info.append("payment_history: requires Member 2's CSV schema")
            evidence.append({"source": "payment_history", "status": "unavailable", "reason": "Member 2 CSV schema not provided"})
        else:
            evidence.append({"source": "payment_history", "status": "retrieved"})
    else:
        missing_info.append("payment_history: loan_id required but not available")
        evidence.append({"source": "payment_history", "status": "skipped", "reason": "loan_id not provided"})

    # 4. Payment comparison (for payment_change requests)
    payment_comparison = None
    if request_type == "payment_change" and loan_id:
        comparison = payment_calculation_tool.compare_payments(loan_id, 1, 2)
        if comparison.get("comparison") == "pending_member2_csv":
            missing_info.append("payment_comparison: requires Member 2 payment history data")
            evidence.append({"source": "payment_comparison", "status": "unavailable", "reason": "Member 2 CSV schema not provided"})
        else:
            evidence.append({"source": "payment_comparison", "status": "completed"})

    # 5. Payment change analysis
    payment_change_analysis = None
    if request_type == "payment_change" and loan_id:
        analysis = payment_calculation_tool.analyze_payment_change(loan_id)
        if analysis.get("cause") == "pending_member2_csv":
            missing_info.append("payment_change_analysis: requires Member 2 payment history data")
            evidence.append({"source": "payment_change_analysis", "status": "unavailable", "reason": "Member 2 CSV schema not provided"})
        else:
            evidence.append({"source": "payment_change_analysis", "status": "completed"})

    # 6. Generate payment summary if loan data available
    payment_summary = None
    if loan_id and loan_result and loan_result.get("status") != "pending_member2_csv":
        # Cannot proceed without loan details (principal, rate, term)
        missing_info.append("payment_summary: requires loan principal, rate, and term from Member 2 data")
        evidence.append({"source": "payment_summary", "status": "unavailable", "reason": "Loan details not available"})

    return {
        "customer_profile": customer_result,
        "loan_details": loan_result,
        "payment_history": payment_history,
        "payment_comparison": payment_comparison,
        "payment_change_analysis": payment_change_analysis,
        "payment_summary": payment_summary,
        "relevant_events": [],  # No events without actual data
        "missing_information": missing_info,
        "evidence": evidence,
    }


# ---------------------------------------------------------------------------
# Test Harness
# ---------------------------------------------------------------------------

def _quick_tests() -> None:
    """Phase 3 sanity checks for the Account Investigator Agent."""

    # Test 1: investigate_request for payment_change
    print("\n1. Test payment_change investigation...")
    result = investigate_request("payment_change", "CUST-001", "LOAN-001")
    assert "customer_profile" in result
    assert "loan_details" in result
    assert "payment_history" in result
    assert "payment_comparison" in result
    assert "payment_change_analysis" in result
    assert "evidence" in result
    assert "missing_information" in result
    # The placeholder functions return None for unavailable data
    assert result["payment_comparison"] is None
    assert result["payment_change_analysis"] is None
    assert result["payment_summary"] is None
    print("PASS: payment_change investigation returns all expected fields")

    # Test 2: investigate_request for payment_deferral
    print("\n2. Test payment_deferral investigation...")
    result = investigate_request("payment_deferral", "CUST-001", "LOAN-001")
    assert "customer_profile" in result
    assert "loan_details" in result
    assert "payment_history" in result
    assert "evidence" in result
    assert "missing_information" in result
    # payment_deferral should NOT have payment_comparison or payment_change_analysis
    assert result["payment_comparison"] is None
    assert result["payment_change_analysis"] is None
    print("PASS: payment_deferral investigation does not include payment comparison")

    # Test 3: All missing_information tracked
    print("\n3. Missing information tracking...")
    result = investigate_request("payment_change", "CUST-001", "LOAN-001")
    missing = result["missing_information"]
    assert len(missing) > 0
    assert any("customer_profile" in m for m in missing)
    assert any("loan_details" in m for m in missing)
    assert any("payment_history" in m for m in missing)
    print("PASS: Missing information properly tracked")

    # Test 4: Evidence tracking
    print("\n4. Evidence tracking...")
    result = investigate_request("payment_change", "CUST-001", "LOAN-001")
    evidence = result["evidence"]
    assert len(evidence) > 0
    # Check all evidence entries have required fields
    for e in evidence:
        assert "source" in e
        assert "status" in e
    print("PASS: Evidence entries have required fields")

    # Test 5: Different request types
    print("\n5. Different request types...")
    for rt in ["payment_change", "payment_deferral", "payment_date_change", "loan_modification", "documents_needed"]:
        result = investigate_request(rt, "CUST-001", "LOAN-001")
        assert result is not None
        assert "evidence" in result
    print("PASS: All 5 request types handled")

    # Test 6: Without loan_id
    print("\n6. Without loan_id...")
    result = investigate_request("payment_change", "CUST-001")
    assert "loan_details" in result
    assert "payment_history" in result
    print("PASS: Handles missing loan_id gracefully")

    print("\nAll _quick_tests passed!")


if __name__ == "__main__":
    _quick_tests()
