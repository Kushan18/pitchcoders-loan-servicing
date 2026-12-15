from __future__ import annotations

from typing import Any, Dict, List, Optional

from backend.app.tools import (
    csv_data_loader,
    document_tool,
    loan_data_tool,
    payment_calculation_tool,
)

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

def investigate_request(
    request_type: str,
    customer_id: str,
    loan_id: Optional[str] = None,
    supplied_loan_data: Optional[Dict[str, Any]] = None,
    supplied_customer_data: Optional[Dict[str, Any]] = None,
    supplied_payment_history: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Investigate a customer request using CSV banking datasets and deterministic tools.

    - Preserves `supplied_*` keyword overrides for isolated synthetic unit testing.
    - Reads real synthetic CSV datasets from `backend/data/csv/` via `csv_data_loader`.
    - Enforces customer-to-loan ownership; never leaks another customer's records.
    - Leaves unavailable or missing attributes as `None` (unknown), never 0 or False.
    """
    if not isinstance(request_type, str) or request_type not in VALID_REQUEST_TYPES:
        raise ValueError(
            f"Invalid request_type '{request_type}'. Must be one of: {VALID_REQUEST_TYPES}"
        )

    evidence: List[Dict[str, Any]] = []
    missing_info: List[str] = []
    csv_unavailable = False
    used_supplied = any(
        x is not None for x in (supplied_loan_data, supplied_customer_data, supplied_payment_history)
    )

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
        try:
            customer_profile = csv_data_loader.get_customer(clean_customer_id)
            if customer_profile is not None:
                evidence.append({
                    "source": "customer_lookup",
                    "data_source": "customers.csv",
                    "status": "retrieved",
                })
            else:
                missing_info.append(f"customer_profile: customer '{clean_customer_id}' not found in customers.csv")
                evidence.append({
                    "source": "customer_lookup",
                    "data_source": "customers.csv",
                    "status": "not_found",
                    "reason": f"Customer '{clean_customer_id}' does not exist in customers.csv",
                })
        except FileNotFoundError as exc:
            csv_unavailable = True
            missing_info.append(f"customer_profile: CSV dataset unavailable ({exc})")
            evidence.append({
                "source": "customer_lookup",
                "data_source": "customers.csv",
                "status": "csv_unavailable",
                "reason": str(exc),
            })

    # 2. Loan account details lookup (with strict customer ownership enforcement)
    loan_details: Optional[Dict[str, Any]] = None
    effective_loan_id = clean_loan_id
    if isinstance(supplied_loan_data, dict):
        loan_details = dict(supplied_loan_data)
        if not effective_loan_id and loan_details.get("loan_id"):
            effective_loan_id = str(loan_details["loan_id"])
        evidence.append({
            "source": "loan_lookup",
            "data_source": "supplied_test_fixture",
            "status": "retrieved",
        })
    elif clean_customer_id:
        try:
            if clean_loan_id:
                loan_details = csv_data_loader.get_loan(clean_loan_id, customer_id=clean_customer_id)
                if loan_details is not None:
                    evidence.append({
                        "source": "loan_lookup",
                        "data_source": "loans.csv",
                        "status": "retrieved",
                    })
                else:
                    unowned = csv_data_loader.get_loan(clean_loan_id)
                    if unowned is not None:
                        missing_info.append(
                            f"loan_details: loan '{clean_loan_id}' does not belong to customer '{clean_customer_id}'"
                        )
                        evidence.append({
                            "source": "loan_lookup",
                            "data_source": "loans.csv",
                            "status": "ownership_mismatch",
                            "reason": "Requested loan_id is not owned by the specified customer_id",
                        })
                    else:
                        missing_info.append(f"loan_details: loan '{clean_loan_id}' not found in loans.csv")
                        evidence.append({
                            "source": "loan_lookup",
                            "data_source": "loans.csv",
                            "status": "not_found",
                            "reason": f"Loan '{clean_loan_id}' not found",
                        })
            else:
                customer_loans = csv_data_loader.get_customer_loans(clean_customer_id)
                if len(customer_loans) == 1:
                    loan_details = dict(customer_loans[0])
                    effective_loan_id = loan_details.get("loan_id")
                    evidence.append({
                        "source": "loan_lookup",
                        "data_source": "loans.csv",
                        "status": "retrieved",
                        "note": "Sole loan automatically selected for customer",
                    })
                elif len(customer_loans) > 1:
                    loan_ids = ", ".join(str(l.get("loan_id")) for l in customer_loans)
                    missing_info.append(
                        f"loan_details: multiple loans ({loan_ids}) exist for customer '{clean_customer_id}'; specify loan_id"
                    )
                    evidence.append({
                        "source": "loan_lookup",
                        "data_source": "loans.csv",
                        "status": "ambiguous_missing_loan_id",
                        "reason": "Multiple loans exist; explicit loan_id required",
                    })
                else:
                    missing_info.append(f"loan_details: no loan records found for customer '{clean_customer_id}'")
                    evidence.append({
                        "source": "loan_lookup",
                        "data_source": "loans.csv",
                        "status": "not_found",
                        "reason": "Customer has no active loans in loans.csv",
                    })
        except FileNotFoundError as exc:
            csv_unavailable = True
            missing_info.append(f"loan_details: CSV dataset unavailable ({exc})")
            evidence.append({
                "source": "loan_lookup",
                "data_source": "loans.csv",
                "status": "csv_unavailable",
                "reason": str(exc),
            })
    else:
        missing_info.append("loan_details: customer_id and loan_id not provided")
        evidence.append({
            "source": "loan_lookup",
            "data_source": "none",
            "status": "skipped",
            "reason": "customer_id not provided",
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
    elif effective_loan_id and clean_customer_id and loan_details is not None:
        try:
            payment_history = csv_data_loader.get_payment_history(
                effective_loan_id,
                customer_id=clean_customer_id,
            )
            if payment_history:
                evidence.append({
                    "source": "payment_history",
                    "data_source": "payment_history.csv",
                    "status": "retrieved",
                    "records": len(payment_history),
                })
            else:
                missing_info.append(
                    f"payment_history: no payment records found for loan '{effective_loan_id}'"
                )
                evidence.append({
                    "source": "payment_history",
                    "data_source": "payment_history.csv",
                    "status": "not_found",
                    "reason": "No payment history rows in payment_history.csv",
                })
        except FileNotFoundError as exc:
            csv_unavailable = True
            missing_info.append(f"payment_history: CSV dataset unavailable ({exc})")
            evidence.append({
                "source": "payment_history",
                "data_source": "payment_history.csv",
                "status": "csv_unavailable",
                "reason": str(exc),
            })
    else:
        missing_info.append("payment_history: verified loan record required before retrieving payments")
        evidence.append({
            "source": "payment_history",
            "data_source": "none",
            "status": "skipped",
            "reason": "loan_details not available",
        })

    # 4. Payment comparison & change analysis (for payment_change requests)
    payment_comparison: Optional[Dict[str, Any]] = None
    payment_change_analysis: Optional[Dict[str, Any]] = None
    if request_type == "payment_change":
        if len(payment_history) >= 2:
            p1 = payment_history[-2].get("period_number") or payment_history[-2].get("month") or (len(payment_history) - 1)
            p2 = payment_history[-1].get("period_number") or payment_history[-1].get("month") or len(payment_history)
            payment_comparison = payment_calculation_tool.compare_payments(
                effective_loan_id or clean_loan_id or "",
                int(p1),
                int(p2),
                customer_id=clean_customer_id,
                supplied_history=payment_history,
            )
            payment_change_analysis = payment_calculation_tool.analyze_payment_change(
                effective_loan_id or clean_loan_id or "",
                customer_id=clean_customer_id,
                supplied_loan=loan_details,
                supplied_history=payment_history,
            )
            evidence.append({
                "source": "payment_comparison",
                "data_source": payment_comparison.get("data_source", "payment_calculation_tool"),
                "status": payment_comparison.get("status", "completed"),
            })
            evidence.append({
                "source": "payment_change_analysis",
                "data_source": payment_change_analysis.get("data_source", "payment_calculation_tool"),
                "status": payment_change_analysis.get("status", "completed"),
            })
            if (
                loan_details is not None
                and "payment_change_evidence" not in loan_details
                and payment_change_analysis.get("evidence_available") is not None
            ):
                loan_details = dict(loan_details)
                loan_details["payment_change_evidence"] = payment_change_analysis["evidence_available"]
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

    # 6. Document submission snapshot when CSV customer exists
    document_summary: Optional[Dict[str, Any]] = None
    if clean_customer_id and not used_supplied and not csv_unavailable:
        doc_res = document_tool.verify_submission(clean_customer_id, loan_id=effective_loan_id)
        if doc_res.get("records_available"):
            document_summary = doc_res
            evidence.append({
                "source": "document_submissions",
                "data_source": "document_submissions.csv",
                "status": "retrieved",
            })

    if used_supplied:
        integration_status = "synthetic_fixture_supplied"
    elif csv_unavailable:
        integration_status = "csv_unavailable"
    else:
        integration_status = "csv_loaded"

    return {
        "request_type": request_type,
        "customer_id": clean_customer_id or None,
        "loan_id": effective_loan_id,
        "customer_profile": customer_profile,
        "loan_details": loan_details,
        "payment_history": payment_history,
        "document_summary": document_summary,
        "calculated_emi": calculated_emi,
        "emi_valid": emi_valid,
        "payment_comparison": payment_comparison,
        "payment_change_analysis": payment_change_analysis,
        "payment_summary": payment_summary,
        "relevant_events": (payment_change_analysis or {}).get("documented_changes", []),
        "missing_information": list(dict.fromkeys(missing_info)),
        "evidence": evidence,
        "integration_status": integration_status,
    }


# ---------------------------------------------------------------------------
# Test Harness
# ---------------------------------------------------------------------------

def _quick_tests() -> None:
    """Phase 3 sanity checks for the Account Investigator Agent (CSV + synthetic fixtures)."""

    # 1. Real CSV retrieval for known customer + loan computes deterministic EMI & comparison
    res_csv = investigate_request("payment_change", "CUST-001", "LOAN-001")
    assert res_csv["integration_status"] == "csv_loaded", res_csv
    assert res_csv["customer_profile"] is not None
    assert res_csv["customer_profile"]["full_name"] == "Aarav Sharma"
    assert res_csv["loan_details"] is not None
    assert res_csv["loan_details"]["loan_id"] == "LOAN-001"
    assert len(res_csv["payment_history"]) >= 2
    assert res_csv["calculated_emi"] == 8791.59
    assert res_csv["emi_valid"] is True
    assert res_csv["payment_comparison"]["status"] == "completed"
    assert res_csv["payment_change_analysis"]["status"] == "completed"
    print("PASS: Real CSV lookup and deterministic payment analysis work for CUST-001 / LOAN-001")

    # 2. Unknown customer returns None cleanly (never fabricates records)
    res_unknown = investigate_request("loan_modification", "CUST-999", "LOAN-999")
    assert res_unknown["customer_profile"] is None
    assert res_unknown["loan_details"] is None
    assert res_unknown["payment_history"] == []
    assert any("not found" in m for m in res_unknown["missing_information"])
    print("PASS: Unknown customer returns None without fabricating records")

    # 3. Cross-customer ownership isolation (CUST-001 cannot access CUST-002's LOAN-003)
    res_iso = investigate_request("loan_modification", "CUST-001", "LOAN-003")
    assert res_iso["loan_details"] is None
    assert res_iso["payment_history"] == []
    assert any("does not belong" in m for m in res_iso["missing_information"])
    print("PASS: Customer ownership isolation blocks cross-customer loan access")

    # 4. All 5 official request types handled
    for rt in VALID_REQUEST_TYPES:
        res_rt = investigate_request(rt, "CUST-001", "LOAN-001")
        assert res_rt["request_type"] == rt
        assert "evidence" in res_rt and "missing_information" in res_rt
    print("PASS: All 5 request types handled cleanly")

    # 5. Invalid request type rejected
    try:
        investigate_request("invalid_type", "CUST-001")
        raise AssertionError("Expected ValueError for invalid request_type")
    except ValueError:
        print("PASS: Invalid request_type rejected")

    # 6. Missing customer_id and loan_id handled explicitly
    res_missing = investigate_request("payment_deferral", "  ")
    assert res_missing["customer_profile"] is None
    assert res_missing["loan_details"] is None
    assert any("customer_id" in m for m in res_missing["missing_information"])
    assert any("loan_details" in m for m in res_missing["missing_information"])
    print("PASS: Missing customer_id and loan_id tracked explicitly")

    # 7. Deterministic financial calculation tools with synthetic test fixture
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
    assert res_calc["integration_status"] == "synthetic_fixture_supplied"
    assert res_calc["calculated_emi"] == 4614.49
    assert res_calc["emi_valid"] is True
    assert res_calc["payment_summary"]["total_principal_paid"] == 100000.0
    assert res_calc["payment_comparison"]["difference"] == 114.49
    print("PASS: Deterministic financial tools compute exact EMI, summary, and comparison")

    print("\nAll Account Investigator _quick_tests passed!")


if __name__ == "__main__":
    _quick_tests()
