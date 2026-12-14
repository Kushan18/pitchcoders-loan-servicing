from __future__ import annotations

from typing import Any, Dict, List, Optional

from backend.app.tools import loan_data_tool, payment_calculation_tool

VALID_REQUEST_TYPES = [
    "payment_change",
    "payment_deferral",
    "payment_date_change",
    "loan_modification",
    "documents_needed",
]


# ---------------------------------------------------------------------------
# Account Investigator Agent
# ---------------------------------------------------------------------------

# Placeholder data access functions - require coordination with Member 2's CSV schema.
# Until Member 2 provides the synthetic CSV datasets and schema, these return
# explicit pending status and do NOT fabricate customer, loan, or payment records.


def _lookup_customer_placeholder(customer_id: str) -> Dict[str, Any]:
    """Placeholder for customer lookup - requires Member 2 CSV schema."""
    return {
        "customer_id": customer_id,
        "data": None,
        "status": "pending_member2_csv",
        "source": "member2_customer_csv (pending)",
        "message": "Customer lookup requires Member 2's CSV schema. "
        "Coordinate with Member 2 before implementing.",
    }


def _lookup_loan_placeholder(loan_id: str) -> Dict[str, Any]:
    """Placeholder for loan lookup - requires Member 2 CSV schema."""
    return {
        "loan_id": loan_id,
        "data": None,
        "status": "pending_member2_csv",
        "source": "member2_loan_csv (pending)",
        "message": "Loan lookup requires Member 2's CSV schema. "
        "Coordinate with Member 2 before implementing.",
    }


def _get_payment_history_placeholder(customer_id: str, loan_id: str) -> Dict[str, Any]:
    """Placeholder for payment history - requires Member 2 CSV schema."""
    return {
        "customer_id": customer_id,
        "loan_id": loan_id,
        "records": [],
        "status": "pending_member2_csv",
        "source": "member2_payment_history_csv (pending)",
        "message": "Payment history lookup requires Member 2's CSV schema. "
        "Coordinate with Member 2 before implementing.",
    }


# ---------------------------------------------------------------------------
# Main Investigation Function
# ---------------------------------------------------------------------------

def investigate_request(
    request_type: str,
    customer_id: str,
    loan_id: Optional[str] = None,
    supplied_loan_data: Optional[Dict[str, Any]] = None,
    supplied_customer_data: Optional[Dict[str, Any]] = None,
    supplied_payment_history: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Investigate a customer request using deterministic tools and explicit source tracking.

    While Member 2's CSV integration is pending:
    - Unavailable customer/loan profiles are returned as None (unknown, never 0 or False).
    - Unavailable payment history is returned as [] with pending_member2_csv evidence.
    - If controlled synthetic test data is explicitly supplied via supplied_* args,
      deterministic financial calculations are run using loan_data_tool and
      payment_calculation_tool.
    """
    if not isinstance(request_type, str) or request_type not in VALID_REQUEST_TYPES:
        raise ValueError(
            f"Invalid request_type '{request_type}'. Must be one of: {VALID_REQUEST_TYPES}"
        )

    evidence: List[Dict[str, Any]] = []
    missing_info: List[str] = []

    clean_customer_id = customer_id.strip() if isinstance(customer_id, str) else ""
    clean_loan_id = loan_id.strip() if isinstance(loan_id, str) and loan_id.strip() else None

    # 1. Customer profile lookup
    customer_profile: Optional[Dict[str, Any]] = None
    if not clean_customer_id:
        missing_info.append("customer_id: required customer identifier is missing")
        evidence.append({
            "source": "customer_lookup",
            "data_source": "none",
            "status": "missing_input",
            "reason": "customer_id not provided",
        })
    elif isinstance(supplied_customer_data, dict):
        customer_profile = dict(supplied_customer_data)
        evidence.append({
            "source": "customer_lookup",
            "data_source": "supplied_test_fixture",
            "status": "retrieved",
        })
    else:
        customer_lookup = _lookup_customer_placeholder(clean_customer_id)
        missing_info.append("customer_profile: requires Member 2's CSV schema")
        evidence.append({
            "source": "customer_lookup",
            "data_source": customer_lookup["source"],
            "status": "pending_member2_csv",
            "reason": "Member 2 CSV schema not provided",
        })

    # 2. Loan account details lookup
    loan_details: Optional[Dict[str, Any]] = None
    if isinstance(supplied_loan_data, dict):
        loan_details = dict(supplied_loan_data)
        evidence.append({
            "source": "loan_lookup",
            "data_source": "supplied_test_fixture",
            "status": "retrieved",
        })
    elif clean_loan_id:
        loan_lookup = _lookup_loan_placeholder(clean_loan_id)
        missing_info.append("loan_details: requires Member 2's CSV schema")
        evidence.append({
            "source": "loan_lookup",
            "data_source": loan_lookup["source"],
            "status": "pending_member2_csv",
            "reason": "Member 2 CSV schema not provided",
        })
    else:
        missing_info.append("loan_details: loan_id not provided and cannot be inferred without Member 2 data")
        evidence.append({
            "source": "loan_lookup",
            "data_source": "none",
            "status": "skipped",
            "reason": "loan_id not provided",
        })

    # 3. Payment history lookup
    payment_history: List[Dict[str, Any]] = []
    if isinstance(supplied_payment_history, list):
        payment_history = list(supplied_payment_history)
        evidence.append({
            "source": "payment_history",
            "data_source": "supplied_test_fixture",
            "status": "retrieved",
        })
    elif clean_loan_id and clean_customer_id:
        history_lookup = _get_payment_history_placeholder(clean_customer_id, clean_loan_id)
        missing_info.append("payment_history: requires Member 2's CSV schema")
        evidence.append({
            "source": "payment_history",
            "data_source": history_lookup["source"],
            "status": "pending_member2_csv",
            "reason": "Member 2 CSV schema not provided",
        })
    else:
        missing_info.append("payment_history: loan_id and customer_id required")
        evidence.append({
            "source": "payment_history",
            "data_source": "none",
            "status": "skipped",
            "reason": "loan_id or customer_id not provided",
        })

    # 4. Payment comparison & change analysis (for payment_change requests)
    payment_comparison: Optional[Dict[str, Any]] = None
    payment_change_analysis: Optional[Dict[str, Any]] = None
    if request_type == "payment_change":
        if clean_loan_id and not payment_history:
            comparison = payment_calculation_tool.compare_payments(clean_loan_id, 1, 2)
            if comparison.get("comparison") == "pending_member2_csv":
                missing_info.append("payment_comparison: requires Member 2 payment history data")
                evidence.append({
                    "source": "payment_comparison",
                    "data_source": "payment_calculation_tool.compare_payments",
                    "status": "pending_member2_csv",
                    "reason": "Member 2 CSV schema not provided",
                })
            analysis = payment_calculation_tool.analyze_payment_change(clean_loan_id)
            if analysis.get("cause") == "pending_member2_csv":
                missing_info.append("payment_change_analysis: requires Member 2 payment history data")
                evidence.append({
                    "source": "payment_change_analysis",
                    "data_source": "payment_calculation_tool.analyze_payment_change",
                    "status": "pending_member2_csv",
                    "reason": "Member 2 CSV schema not provided",
                })
        elif len(payment_history) >= 2:
            prev_amt = payment_history[-2].get("amount")
            curr_amt = payment_history[-1].get("amount")
            if isinstance(prev_amt, (int, float)) and isinstance(curr_amt, (int, float)):
                diff = round(float(curr_amt) - float(prev_amt), 2)
                payment_comparison = {
                    "previous_amount": float(prev_amt),
                    "current_amount": float(curr_amt),
                    "difference": diff,
                    "data_source": "deterministic_arithmetic",
                }
                evidence.append({
                    "source": "payment_comparison",
                    "data_source": "supplied_payment_history",
                    "status": "completed",
                })
            else:
                missing_info.append("payment_comparison: payment records lack numeric 'amount' fields")
        else:
            missing_info.append("payment_comparison: requires at least 2 payment history records")
            evidence.append({
                "source": "payment_comparison",
                "data_source": "none",
                "status": "unavailable",
                "reason": "insufficient payment history records",
            })

    # 5. Deterministic financial calculation tools when loan parameters are available
    payment_summary: Optional[Dict[str, Any]] = None
    calculated_emi: Optional[float] = None
    emi_valid: Optional[bool] = None

    if loan_details is not None:
        principal = loan_details.get("principal")
        annual_rate = loan_details.get("annual_rate")
        term_months = loan_details.get("term_months")
        if principal is not None and annual_rate is not None and term_months is not None:
            calculated_emi = loan_data_tool.calculate_emi(principal, annual_rate, term_months)
            payment_summary = payment_calculation_tool.generate_payment_summary(
                principal, annual_rate, term_months
            )
            evidence.append({
                "source": "payment_summary",
                "data_source": "payment_calculation_tool.generate_payment_summary",
                "status": "completed",
            })
            stated_emi = loan_details.get("stated_emi")
            if stated_emi is not None:
                emi_valid = payment_calculation_tool.validate_emi_calculated(
                    calculated_emi, stated_emi
                )
                evidence.append({
                    "source": "emi_validation",
                    "data_source": "payment_calculation_tool.validate_emi_calculated",
                    "status": "completed",
                })
        else:
            missing_info.append(
                "payment_summary: requires principal, annual_rate, and term_months in loan_details"
            )
            evidence.append({
                "source": "payment_summary",
                "data_source": "payment_calculation_tool.generate_payment_summary",
                "status": "unavailable",
                "reason": "loan principal, annual_rate, or term_months not provided",
            })

    return {
        "request_type": request_type,
        "customer_id": clean_customer_id or None,
        "loan_id": clean_loan_id,
        "customer_profile": customer_profile,
        "loan_details": loan_details,
        "payment_history": payment_history,
        "calculated_emi": calculated_emi,
        "emi_valid": emi_valid,
        "payment_comparison": payment_comparison,
        "payment_change_analysis": payment_change_analysis,
        "payment_summary": payment_summary,
        "relevant_events": [],
        "missing_information": list(dict.fromkeys(missing_info)),
        "evidence": evidence,
        "integration_status": "pending_member2_csv"
        if (customer_profile is None or loan_details is None)
        else "synthetic_fixture_supplied",
    }


# ---------------------------------------------------------------------------
# Test Harness
# ---------------------------------------------------------------------------

def _quick_tests() -> None:
    """Phase 3 sanity checks for the Account Investigator Agent (synthetic fixtures only)."""

    # 1. Pending CSV integration returns None (never fake 0/False/completed)
    res_pending = investigate_request("payment_change", "CUST-001", "LOAN-001")
    assert res_pending["customer_profile"] is None
    assert res_pending["loan_details"] is None
    assert res_pending["payment_history"] == []
    assert res_pending["calculated_emi"] is None
    assert res_pending["emi_valid"] is None
    assert res_pending["payment_summary"] is None
    assert res_pending["integration_status"] == "pending_member2_csv"
    assert any("customer_profile" in m for m in res_pending["missing_information"])
    assert any("loan_details" in m for m in res_pending["missing_information"])
    assert any("payment_history" in m for m in res_pending["missing_information"])
    assert all(e["status"] != "completed" for e in res_pending["evidence"])
    print("PASS: Pending CSV state reports None/unknown and never falsely marks completed")

    # 2. All 5 official request types handled
    for rt in VALID_REQUEST_TYPES:
        res_rt = investigate_request(rt, "CUST-001", "LOAN-001")
        assert res_rt["request_type"] == rt
        assert "evidence" in res_rt and "missing_information" in res_rt
    print("PASS: All 5 request types handled cleanly")

    # 3. Invalid request type rejected
    try:
        investigate_request("invalid_type", "CUST-001")
        raise AssertionError("Expected ValueError for invalid request_type")
    except ValueError:
        print("PASS: Invalid request_type rejected")

    # 4. Missing customer_id and loan_id handled explicitly
    res_missing = investigate_request("payment_deferral", "  ")
    assert res_missing["customer_profile"] is None
    assert res_missing["loan_details"] is None
    assert any("customer_id" in m for m in res_missing["missing_information"])
    assert any("loan_details" in m for m in res_missing["missing_information"])
    print("PASS: Missing customer_id and loan_id tracked explicitly")

    # 5. Deterministic financial calculation tools with synthetic test fixture
    synthetic_loan = {
        "loan_id": "SYNTH-LOAN-001",
        "principal": 100000,
        "annual_rate": 10,
        "term_months": 24,
        "stated_emi": 4614.49,
    }
    synthetic_payments = [{"month": 1, "amount": 4500.0}, {"month": 2, "amount": 4614.49}]
    res_calc = investigate_request(
        "payment_change",
        "SYNTH-CUST-001",
        "SYNTH-LOAN-001",
        supplied_loan_data=synthetic_loan,
        supplied_customer_data={"customer_id": "SYNTH-CUST-001", "type": "synthetic_fixture"},
        supplied_payment_history=synthetic_payments,
    )
    assert res_calc["calculated_emi"] == 4614.49
    assert res_calc["emi_valid"] is True
    assert res_calc["payment_summary"]["total_principal_paid"] == 100000.0
    assert res_calc["payment_comparison"]["difference"] == 114.49
    print("PASS: Deterministic financial tools compute exact EMI, summary, and comparison")

    print("\nAll Account Investigator _quick_tests passed!")


if __name__ == "__main__":
    _quick_tests()
