from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from backend.app.tools.loan_data_tool import amortization_schedule


# ---------------------------------------------------------------------------
# Payment Comparison
# ---------------------------------------------------------------------------

def compare_payments(loan_id: str, period1: int, period2: int) -> dict:
    """Compare EMI amounts between two payment periods.

    Placeholder until Member 2 provides payment history CSV data.
    Do not present as completed comparison.
    """
    return {
        "loan_id": loan_id,
        "period1": period1,
        "period2": period2,
        "comparison": "pending_member2_csv",
        "message": "Payment comparison requires Member 2's CSV payment history data. "
        "Coordinate with Member 2 before implementing.",
    }


# ---------------------------------------------------------------------------
# Payment Change Analysis
# ---------------------------------------------------------------------------

def analyze_payment_change(loan_id: str) -> dict:
    """Analyze what caused a payment change.

    Placeholder until Member 2 provides payment history CSV data.
    Do not present as completed analysis.
    """
    return {
        "loan_id": loan_id,
        "cause": "pending_member2_csv",
        "evidence": "Payment change analysis requires Member 2's CSV payment history data. "
        "Coordinate with Member 2 before implementing.",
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
