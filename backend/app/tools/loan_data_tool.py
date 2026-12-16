from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple, Union

# ---------------------------------------------------------------------------
# Utility: reject Booleans passed as numbers
# ---------------------------------------------------------------------------
def _reject_bool(val: Any, name: str) -> None:
    """Raise ValueError if *val* is a Boolean, since Booleans are subclasses
    of int but not valid monetary amounts."""
    if isinstance(val, bool):
        raise ValueError(f"{name} must be a numeric value, not a Boolean")


# ---------------------------------------------------------------------------
# Utility: safe Decimal conversion – single point used by all functions
# ---------------------------------------------------------------------------
def _to_decimal(value: Any) -> Optional[Decimal]:
    """Convert *value* to ``Decimal``; return ``None`` if the value is
    meaningless (``None``, NaN, Infinity, Booleans, unparseable strings).

    This is the *only* Decimal conversion helper in this module, ensuring
    consistent behaviour across ``calculate_emi()``, ``validate_emi()``,
    ``amortization_schedule()``, and ``calculate_principal_interest_split()``.

    Booleans are explicitly rejected even though they are subclasses of int,
    because passing ``True``/``False`` as principal/rate/term does not make
    semantic sense for a financial POC.
    """
    if value is None:
        return None
    _reject_bool(value, "_to_decimal")
    try:
        d = Decimal(str(value))
        if not d.is_finite():
            return None
        return d
    except (InvalidOperation, TypeError, ValueError):
        return None


# ------- Principal‐precision validator (applied in 3 functions) -------
def _validate_principal_precision(principal: Union[str, int, float]) -> Decimal:
    """Validate that *principal* has at most 2 decimal places (currency
    convention).  Returns the Decimal value if valid, raises ValueError
    otherwise.

    The check uses ``Decimal.as_tuple().exponent``:
    - ``exponent >= -2``  → at most 2 decimal places (e.g. 1000, 1000.5, 1000.50)
    - ``exponent < -2``   → more than 2 decimal places (e.g. 1000.555) → reject
    """
    d = _to_decimal(principal)
    if d is None:
        raise ValueError("principal must be a valid numeric value")
    # Precision check: reject if exponent < -2 (more than 2 decimal places)
    if d.as_tuple().exponent < -2:
        raise ValueError(
            f"principal must have at most 2 decimal places (currency convention); "
            f"got {principal!r} (exponent {d.as_tuple().exponent})"
        )
    return d


# ---------------------------------------------------------------------------
# 1. Authoritative EMI calculation – single implementation
# ---------------------------------------------------------------------------

def calculate_emi(
    principal: Union[str, int, float],
    annual_rate: Union[str, int, float],
    term_months: Union[str, int, float],
) -> float:
    """Calculate the Equated Monthly Installment (EMI).

    This is the **one authoritative implementation** for EMI calculation in
    the POC.  All other components must import and use this function – never
    duplicate the formula.

    Parameters
    ----------
    principal : Union[str, int, float]
        Loan principal amount.  Must be a positive number > 0.
    annual_rate : Union[str, int, float]
        Annual interest rate as a **percentage** (e.g. ``10`` means 10 % per
        annum).  Must be >= 0.
    term_months : Union[str, int, float]
        Loan term in months.  Must be a positive integer > 0.

    Returns
    -------
    float
        EMI amount rounded to 2 decimal places using ROUND_HALF_UP.

    Raises
    ------
    ValueError
        If any input is invalid (including principal with >2 decimal places).
    """
    # ---- Reject Booleans explicitly (they are subclasses of int) ----
    _reject_bool(principal, "principal")
    _reject_bool(annual_rate, "annual_rate")
    _reject_bool(term_months, "term_months")

    # ---- Safe Decimal conversion ----
    p_decimal = _to_decimal(principal)
    r_decimal = _to_decimal(annual_rate)
    n_decimal = _to_decimal(term_months)

    # ---- Validate converted values ----
    if p_decimal is None or p_decimal <= 0:
        raise ValueError("principal must be a positive number")
    # ---- Principal precision: at most 2 decimal places ----
    p_decimal = _validate_principal_precision(principal)
    if r_decimal is None:
        raise ValueError("annual_rate must be a valid numeric value")
    if r_decimal < 0:
        raise ValueError("annual_rate must be non‑negative (percentage)")
    if n_decimal is None or n_decimal <= 0:
        raise ValueError("term_months must be a positive number")

    # ---- Validate that term_months is a whole number of months ----
    try:
        n_int = int(n_decimal)
        if n_decimal != Decimal(str(n_int)):
            raise ValueError("term_months must be a whole number of months")
    except (ValueError, TypeError):
        raise ValueError("term_months must be a valid integer")

    n = Decimal(str(int(n_decimal)))  # number of payments
    p = p_decimal  # principal (already precision‑validated)
    # ---- Monthly decimal rate: annual percentage / 100 / 12 ----
    r = r_decimal / Decimal("1200")  # e.g. 10% annual → 0.008333... monthly

    # ---- Zero‑interest loan ----
    if r == 0:
        emi = (p / n).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return float(emi)

    # ---- Standard EMI: P * r * (1+r)^n / ((1+r)^n - 1) ----
    power = (Decimal("1") + r) ** n
    emi_numer = p * r * power
    emi_denom = power - Decimal("1")

    if emi_denom == 0:
        raise ValueError("EMI denominator became zero – check inputs")

    emi = (emi_numer / emi_denom).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )

    return float(emi)


# ---------------------------------------------------------------------------
# 2. EMI validation against a stated value
# ---------------------------------------------------------------------------

def validate_emi(
    calculated: float,
    stated: float,
    tolerance: float = 1.0,
) -> bool:
    """Validate that a stated EMI is within *tolerance* of the calculated one.

    Parameters
    ----------
    calculated : float
        EMI produced by ``calculate_emi()``.
    stated : float
        EMI value to validate (e.g. from customer records or user input).
    tolerance : float, optional
        Acceptable absolute difference (default ``1.0`` currency unit).

    Returns
    -------
    bool
        ``True`` if ``abs(calculated - stated) <= tolerance``, else ``False``.

    Raises
    ------
    ValueError
        If *tolerance* is negative, infinite, or a Boolean.
    """
    # ---- Validate tolerance ----
    _reject_bool(tolerance, "tolerance")
    if tolerance is None or not isinstance(tolerance, (int, float)):
        raise ValueError("tolerance must be a numeric value")
    if tolerance < 0:
        raise ValueError("tolerance must be non‑negative")
    try:
        tol_decimal = Decimal(str(tolerance))
        if not tol_decimal.is_finite():
            raise ValueError("tolerance must be a finite number")
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("tolerance must be a valid numeric value")

    # ---- Use Decimal for the comparison to avoid floating-point drift ----
    try:
        calc_d = Decimal(str(calculated))
        stated_d = Decimal(str(stated))
        tol_d = Decimal(str(tolerance))
        diff = abs(calc_d - stated_d)
        return diff <= tol_d
    except (TypeError, ValueError, InvalidOperation):
        # If the conversion itself fails, return False rather than raise.
        # This is intentional: ``validate_emi()`` is designed to be
        # ``safe`` – it never crashes on bad input, it just returns ``False``.
        return False


# ---------------------------------------------------------------------------
# 3. Amortization: full schedule with final-payment reconciliation
# ---------------------------------------------------------------------------

def amortization_schedule(
    principal: Union[str, int, float],
    annual_rate: Union[str, int, float],
    term_months: Union[str, int, float],
) -> Dict[str, Dict[str, float]]:
    """Generate a full amortization schedule for a loan.

    This function iterates month‑by‑month using the authoritative
    ``calculate_emi()`` and the outstanding‑principal balance approach so
    that the total of all principal portions equals the original principal
    exactly (under the ROUND_HALF_UP rounding convention).

    The returned dict keys are string month numbers (``"1"``, ``"2"``, …,
    ``"N"``).  Each value is a dict with ``"emi"``, ``"interest"``,
    ``"principal"``, and ``"remaining_balance"``.

    Key rounding discipline (Phase 1 POC):
    - At each month, interest is computed on the *current* outstanding
      balance, then rounded to 2 decimal places (ROUND_HALF_UP).
    - The principal portion is EMI minus the **rounded** interest.
    - The outstanding balance is updated by subtracting the rounded
      principal portion.
    - **Early payoff rule**: if the regular EMI (rounded) is greater than or
      equal to the outstanding balance plus that month's interest, adjust
      that month's payment to exactly clear the loan:
        * ``EMI``  = outstanding principal + current month's interest
        * ``Principal`` = outstanding principal
        * ``Interest`` = current month's interest (rounded)
        * ``Remaining balance`` = 0.00
      * No further months are generated.
    - **Final month reconciliation** (if loop completes without early payoff):
      - The last month's principal is adjusted to bring the remaining balance
        exactly to zero.
      - The final EMI = principal + interest (explicitly forced).

    Returns
    -------
    Dict[str, Dict[str, float]]
        Amortization schedule.  Example:

        {
            "1": {"emi": 322.53, "interest": 8.33, "principal": 314.20,
                  "remaining_balance": 685.80},
            "2": {"emi": 322.53, "interest": 5.61, "principal": 316.92,
                  "remaining_balance": 368.88},
            …
        }

    Raises
    ------
    ValueError
        If any input is invalid.
    """
    # ---- Validate inputs (shared validation) ----
    _reject_bool(principal, "principal")
    _reject_bool(annual_rate, "annual_rate")
    _reject_bool(term_months, "term_months")

    p_decimal = _to_decimal(principal)
    r_decimal = _to_decimal(annual_rate)
    n_decimal = _to_decimal(term_months)

    if p_decimal is None or p_decimal <= 0:
        raise ValueError("principal must be a positive number")
    # ---- Principal precision validation ----
    p_decimal = _validate_principal_precision(principal)
    if r_decimal is None:
        raise ValueError("annual_rate must be a valid numeric value")
    if r_decimal < 0:
        raise ValueError("annual_rate must be non‑negative (percentage)")
    if n_decimal is None or n_decimal <= 0:
        raise ValueError("term_months must be a positive number")

    # ---- Validate whole-number of months ----
    try:
        n_int = int(n_decimal)
        if n_decimal != Decimal(str(n_int)):
            raise ValueError("term_months must be a whole number of months")
    except (ValueError, TypeError):
        raise ValueError("term_months must be a valid integer")

    int_term = int(n_decimal)  # total number of payments

    # ---- Compute the authoritative EMI once ----
    emi_float = calculate_emi(principal, annual_rate, term_months)

    # ---- Monthly decimal rate ----
    r = r_decimal / Decimal("1200")  # percentage → monthly decimal

    # ---- Outstanding principal starts at the full principal ----
    outstanding = p_decimal

    schedule: Dict[str, Dict[str, float]] = {}

    # ---- Month‑by‑month amortization loop ----
    for month in range(1, int_term + 1):
        # Interest for this month on the current outstanding balance
        interest_unrounded = outstanding * r

        # Round interest to 2 decimal places (ROUND_HALF_UP)
        interest_rounded = interest_unrounded.quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

        # Check for early payoff: if EMI >= outstanding + interest, adjust and finalise
        emi_rounded_float = float(round(emi_float, 2))
        if emi_rounded_float >= float(outstanding) + float(interest_rounded):
            # ---- EARLY PAYOFF ----
            # Adjusted payment = outstanding principal + current month's interest
            adjusted_payment = outstanding + interest_rounded
            adjusted_emi = float(adjusted_payment.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
            adjusted_principal = outstanding.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            adjusted_interest = interest_rounded  # already rounded
            # Remaining balance is forced to zero
            remaining_balance = Decimal("0.00")

            schedule[str(month)] = {
                "emi": adjusted_emi,
                "interest": float(adjusted_interest),
                "principal": float(adjusted_principal),
                "remaining_balance": float(remaining_balance),
            }
            # Stop generating further payments – loan is paid off
            break

        else:
            # Regular month: principal = EMI (rounded) - interest (rounded)
            principal_portion_unrounded = Decimal(str(round(emi_float, 2))) - interest_rounded

            # Round principal portion to 2 decimal places
            principal_portion_rounded = principal_portion_unrounded.quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )

            # Update outstanding balance by subtracting the rounded principal
            outstanding = outstanding - principal_portion_rounded

            # *** RAISE on any negative balance (unexpected calculation error) ***
            if outstanding < 0:
                raise ValueError(
                    f"Calculation error: negative outstanding balance {outstanding} at month {month}"
                )

            # Record this month's entry
            schedule[str(month)] = {
                "emi": float(round(emi_float, 2)),
                "interest": float(interest_rounded),
                "principal": float(principal_portion_rounded),
                "remaining_balance": float(outstanding),
            }

    # *** POST‑LOOP: ensure final balance is zero and total principal = original principal ***
    if int_term > 0 and schedule:
        last_key = str(max(int(k) for k in schedule.keys()))
        last_entry = schedule[last_key]
        
        # If the last remaining_balance is not zero, adjust it
        if last_entry["remaining_balance"] != 0.0:
            # Get current principal + interest from the entry, force EMI = principal + interest,
            # and set balance = 0
            new_principal = float(
                (Decimal(str(last_entry["emi"])) - Decimal(str(last_entry["interest"]))).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
            )
            new_interest = float(last_entry["interest"])
            
            schedule[last_key] = {
                "emi": float(
                    (Decimal(str(new_principal)) + Decimal(str(new_interest))).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )
                ),
                "interest": new_interest,
                "principal": new_principal,
                "remaining_balance": 0.0,
            }

    # Verify total principal equals original principal
    total_principal_paid = sum(
        Decimal(str(entry["principal"])) for entry in schedule.values()
    )
    if total_principal_paid != p_decimal:
        # Re-adjust: redistribute the difference to the last month's principal
        difference = p_decimal - total_principal_paid
        last_key = str(max(int(k) for k in schedule.keys()))
        adjusted_principal = (
            Decimal(str(schedule[last_key]["principal"])) + difference
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        adjusted_emi = (
            adjusted_principal + Decimal(str(schedule[last_key]["interest"]))
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        schedule[last_key]["principal"] = float(adjusted_principal)
        schedule[last_key]["remaining_balance"] = 0.0
        # Adjust EMI = principal + interest (rounded)
        schedule[last_key]["emi"] = float(adjusted_emi)

    return schedule


def calculate_principal_interest_split(
    principal: Union[str, int, float],
    annual_rate: Union[str, int, float],
    term_months: Union[str, int, float],
    payment_month: int,
) -> Tuple[float, float]:
    """Return (principal_portion, interest_portion) for *payment_month*.

    This function uses the **amortization schedule** under the hood so that
    the final-payment reconciliation is consistent with the full schedule.

    Parameters
    ----------
    principal : Union[str, int, float]
        Original loan principal.  Must be > 0.
    annual_rate : Union[str, int, float]
        Annual interest rate as a **percentage** (e.g. ``10`` = 10 %).
    term_months : Union[str, int, float]
        Total number of monthly payments in the loan.
    payment_month : int
        1‑based index of the payment for which the split is required.
        Must satisfy ``1 <= payment_month <= term_months``.

    Returns
    -------
    Tuple[float, float]
        (principal_portion, interest_portion) for the requested payment,
        each rounded to 2 decimal places.

    Raises
    ------
    ValueError
        If any input is invalid or ``payment_month`` is outside the loan term.
    """
    # ---- Validate Booleans for all numeric inputs ----
    _reject_bool(principal, "principal")
    _reject_bool(annual_rate, "annual_rate")
    _reject_bool(term_months, "term_months")
    _reject_bool(payment_month, "payment_month")  # must not be True/False

    # ---- Safe Decimal conversion ----
    p_decimal = _to_decimal(principal)
    r_decimal = _to_decimal(annual_rate)
    n_decimal = _to_decimal(term_months)

    if p_decimal is None or p_decimal <= 0:
        raise ValueError("principal must be a positive number")
    # ---- Principal precision: at most 2 decimal places ----
    p_decimal = _validate_principal_precision(principal)
    if r_decimal is None:
        raise ValueError("annual_rate must be a valid numeric value")
    if r_decimal < 0:
        raise ValueError("annual_rate must be non‑negative (percentage)")
    if n_decimal is None or n_decimal <= 0:
        raise ValueError("term_months must be a positive number")

    # ---- Validate whole number of months ----
    try:
        n_int = int(n_decimal)
        if n_decimal != Decimal(str(n_int)):
            raise ValueError("term_months must be a whole number of months")
    except (ValueError, TypeError):
        raise ValueError("term_months must be a valid integer")

    int_term = int(n_decimal)

    # ---- Validate payment_month range ----
    if not isinstance(payment_month, int):
        raise ValueError("payment_month must be an integer")
    if payment_month < 1 or payment_month > int_term:
        raise ValueError(
            f"payment_month={payment_month} is outside the loan term "
            f"(1..{int_term})"
        )

    # ---- Build the amortization schedule and return the requested month ----
    schedule = amortization_schedule(principal, annual_rate, term_months)
    month_key = str(payment_month)
    if month_key not in schedule:
        raise ValueError("payment_month not found in schedule")  # should not happen

    entry = schedule[month_key]
    return (entry["principal"], entry["interest"])
