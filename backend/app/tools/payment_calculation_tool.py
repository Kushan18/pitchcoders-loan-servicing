from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional

from backend.app.tools import csv_data_loader
from backend.app.tools.loan_data_tool import amortization_schedule, calculate_emi


# ---------------------------------------------------------------------------
# Payment Comparison
# ---------------------------------------------------------------------------

def compare_payments(
    loan_id: str,
    period1: int,
    period2: int,
    customer_id: Optional[str] = None,
    supplied_history: Optional[List[Dict[str, Any]]] = None,
) -> dict:
    """Compare EMI amounts between two payment periods using CSV or supplied history."""
    if not isinstance(loan_id, str) or not loan_id.strip():
        return {
            "loan_id": loan_id,
            "period1": period1,
            "period2": period2,
            "status": "missing_input",
            "comparison": None,
            "difference": None,
            "message": "loan_id is required to compare payments.",
        }

    try:
        history = (
            list(supplied_history)
            if supplied_history is not None
            else csv_data_loader.get_payment_history(loan_id.strip(), customer_id=customer_id)
        )
    except FileNotFoundError as exc:
        return {
            "loan_id": loan_id,
            "period1": period1,
            "period2": period2,
            "status": "csv_unavailable",
            "comparison": None,
            "difference": None,
            "message": str(exc),
        }

    def _find_period(target: int) -> Optional[Dict[str, Any]]:
        for rec in history:
            p = rec.get("period_number") or rec.get("month") or rec.get("period")
            if p == target:
                return rec
        if 1 <= target <= len(history):
            return history[target - 1]
        return None

    rec1 = _find_period(period1)
    rec2 = _find_period(period2)
    if rec1 is None or rec2 is None:
        return {
            "loan_id": loan_id,
            "period1": period1,
            "period2": period2,
            "status": "insufficient_data",
            "comparison": None,
            "difference": None,
            "message": f"Payment records for period {period1} and/or period {period2} were not found.",
        }

    amt1 = rec1.get("amount_paid") if rec1.get("amount_paid") is not None else rec1.get("amount")
    amt2 = rec2.get("amount_paid") if rec2.get("amount_paid") is not None else rec2.get("amount")
    if not isinstance(amt1, (int, float)) or not isinstance(amt2, (int, float)):
        return {
            "loan_id": loan_id,
            "period1": period1,
            "period2": period2,
            "status": "invalid_data",
            "comparison": None,
            "difference": None,
            "message": "Numeric payment amounts are unavailable for one or both periods.",
        }

    diff = round(float(amt2) - float(amt1), 2)
    direction = "increased" if diff > 0 else ("decreased" if diff < 0 else "unchanged")
    return {
        "loan_id": loan_id,
        "period1": period1,
        "period2": period2,
        "period1_amount": float(amt1),
        "period2_amount": float(amt2),
        "difference": diff,
        "comparison": direction,
        "status": "completed",
        "data_source": "supplied_history" if supplied_history is not None else "payment_history.csv",
        "message": f"Payment {direction} by {diff:.2f} between period {period1} and period {period2}.",
    }


# ---------------------------------------------------------------------------
# Payment Change Analysis
# ---------------------------------------------------------------------------

def analyze_payment_change(
    loan_id: str,
    customer_id: Optional[str] = None,
    supplied_loan: Optional[Dict[str, Any]] = None,
    supplied_history: Optional[List[Dict[str, Any]]] = None,
) -> dict:
    """Analyze payment changes from CSV or supplied payment history and loan terms."""
    if not isinstance(loan_id, str) or not loan_id.strip():
        return {
            "loan_id": loan_id,
            "status": "missing_input",
            "cause": None,
            "evidence_available": None,
            "documented_changes": [],
            "message": "loan_id is required for payment change analysis.",
        }

    try:
        loan = (
            dict(supplied_loan)
            if supplied_loan is not None
            else csv_data_loader.get_loan(loan_id.strip(), customer_id=customer_id)
        )
        history = (
            list(supplied_history)
            if supplied_history is not None
            else csv_data_loader.get_payment_history(loan_id.strip(), customer_id=customer_id)
        )
    except FileNotFoundError as exc:
        return {
            "loan_id": loan_id,
            "status": "csv_unavailable",
            "cause": None,
            "evidence_available": None,
            "documented_changes": [],
            "message": str(exc),
        }

    if not history:
        return {
            "loan_id": loan_id,
            "status": "insufficient_data",
            "cause": None,
            "evidence_available": None,
            "documented_changes": [],
            "message": f"No payment history records found for loan '{loan_id}'.",
        }

    documented_changes: List[Dict[str, Any]] = []
    for idx, rec in enumerate(history):
        prev_rec = history[idx - 1] if idx > 0 else None
        curr_amt = rec.get("amount_paid") if rec.get("amount_paid") is not None else rec.get("amount")
        prev_amt = (
            (prev_rec.get("amount_paid") if prev_rec.get("amount_paid") is not None else prev_rec.get("amount"))
            if prev_rec
            else None
        )
        reason = rec.get("payment_change_reason")
        ev = rec.get("payment_change_evidence")
        delta = (
            round(float(curr_amt) - float(prev_amt), 2)
            if isinstance(curr_amt, (int, float)) and isinstance(prev_amt, (int, float))
            else None
        )
        if reason or (delta is not None and abs(delta) > 0.01) or ev is not None:
            documented_changes.append({
                "payment_id": rec.get("payment_id"),
                "period_number": rec.get("period_number") or (idx + 1),
                "due_date": rec.get("due_date"),
                "paid_date": rec.get("paid_date"),
                "previous_amount": float(prev_amt) if isinstance(prev_amt, (int, float)) else None,
                "new_amount": float(curr_amt) if isinstance(curr_amt, (int, float)) else None,
                "delta": delta,
                "reason": reason,
                "payment_change_evidence": ev,
            })

    deterministic_emi = None
    if loan and all(loan.get(k) is not None for k in ("principal", "annual_rate", "term_months")):
        deterministic_emi = calculate_emi(loan["principal"], loan["annual_rate"], loan["term_months"])

    if documented_changes:
        latest = documented_changes[-1]
        cause = latest.get("reason") or ("emi_amount_changed" if latest.get("delta") else None)
        evidence_available = latest.get("payment_change_evidence")
    else:
        cause = "no_payment_change_detected"
        evidence_available = None

    return {
        "loan_id": loan_id,
        "status": "completed",
        "cause": cause,
        "evidence_available": evidence_available,
        "documented_changes": documented_changes,
        "deterministic_emi": deterministic_emi,
        "records_analyzed": len(history),
        "data_source": "supplied_history" if supplied_history is not None else "payment_history.csv",
        "message": (
            f"Analyzed {len(history)} payment record(s); identified {len(documented_changes)} change event(s)."
        ),
    }


# ---------------------------------------------------------------------------
# EMI Validation (delegate to loan_data_tool)
# ---------------------------------------------------------------------------

def validate_emi_calculated(calculated: float, stated: float, tolerance: float = 1.0) -> bool:
    """Validate that a stated EMI is within tolerance of the calculated one.

    Use loan_data_tool.validate_emi() for the actual check.
    """
    from backend.app.tools.loan_data_tool import validate_emi
    return validate_emi(calculated, stated, tolerance)


# ---------------------------------------------------------------------------
# Payment Summary (using amortization_schedule for precision)
# ---------------------------------------------------------------------------

def generate_payment_summary(loan_principal: float, annual_rate: float, term_months: int) -> dict:
    """Generate a payment summary with precise interest calculation.

    Uses amortization_schedule() so total principal matches the original principal
    exactly (under ROUND_HALF_UP rounding).  No duplicate EMI formula.

    Raises:
        ValueError: If the schedule's total principal does not match the original
            principal, indicating a calculation inconsistency.
    """
    schedule = amortization_schedule(str(loan_principal), annual_rate, term_months)

    total_principal_dec = sum(
        (Decimal(str(entry["principal"])) for entry in schedule.values()),
        Decimal("0.00"),
    ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    total_interest_dec = sum(
        (Decimal(str(entry["interest"])) for entry in schedule.values()),
        Decimal("0.00"),
    ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    expected_principal_dec = Decimal(str(loan_principal)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )

    # Verify reconciliation using exact Decimal arithmetic
    if total_principal_dec != expected_principal_dec:
        raise ValueError(
            "Schedule principal reconciliation failed: "
            f"expected {expected_principal_dec}, got {total_principal_dec}. "
            "The amortization schedule produced inconsistent results."
        )

    return {
        "loan_principal": loan_principal,
        "annual_rate_percent": annual_rate,
        "term_months": term_months,
        "total_principal_paid": float(total_principal_dec),
        "total_interest": float(total_interest_dec),
        "message": "Payment summary generated using authoritative amortization schedule.",
    }
