"""Authoritative backend loan balance & payment ledger calculation service.

Implements deterministic Decimal (`ROUND_HALF_UP`) amortization and balance tracking
from verified loan contracts, confirmed payment records, and dated interest-rate
revisions:

    interest_charged = opening_balance * (applicable_annual_rate / 100 / 12)
    principal_repaid = payment_amount - interest_charged
    closing_balance  = opening_balance + interest_charged - payment_amount

Never invents missing interest rates or fabricates balance history when a payment
carries an unverified rate-revision flag without a corresponding dated revision row.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from backend.app.tools.loan_data_tool import calculate_emi

TWO_DP = Decimal("0.01")
TWELVE = Decimal("12")
HUNDRED = Decimal("100")

CONFIRMED_PAYMENT_STATUSES = frozenset({"paid", "confirmed", "completed", "settled"})
NON_CONFIRMED_PAYMENT_STATUSES = frozenset({"pending", "unpaid", "failed", "reversed", "cancelled", "void"})
RATE_REVISION_KEYWORDS = ("interest rate revision", "rate revision", "rate conversion", "rate change")


def _to_decimal(value: Any, *, field_name: str = "value") -> Decimal:
    if value is None or isinstance(value, bool):
        raise ValueError(f"Invalid decimal for {field_name}: {value!r}")
    try:
        return Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Invalid decimal for {field_name}: {value!r}") from exc


def _q2(value: Decimal) -> Decimal:
    return value.quantize(TWO_DP, rounding=ROUND_HALF_UP)


def _parse_iso_date(value: Any) -> Optional[date]:
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def _normalize_payment_status(record: Dict[str, Any]) -> str:
    raw_status = record.get("status")
    if raw_status is not None and str(raw_status).strip() != "":
        return str(raw_status).strip().lower()
    paid_date = str(record.get("paid_date") or "").strip()
    raw_amt = record.get("amount_paid")
    if raw_amt is None:
        raw_amt = record.get("amount")
    try:
        amount_dec = Decimal(str(raw_amt)) if raw_amt is not None else Decimal("0")
    except InvalidOperation:
        amount_dec = Decimal("0")
    if paid_date and amount_dec > 0:
        return "confirmed"
    return "pending"


def _is_rate_revision_reason(reason: Any) -> bool:
    if not reason:
        return False
    low = str(reason).strip().lower()
    return any(kw in low for kw in RATE_REVISION_KEYWORDS)


def _applicable_annual_rate(
    base_rate: Decimal,
    revisions: Sequence[Dict[str, Any]],
    period_date: Optional[date],
) -> Tuple[Decimal, bool, Optional[Dict[str, Any]]]:
    """Return (applicable_annual_rate, revision_applied, revision_row) for a period date.

    Revisions apply strictly from their effective_date forward — never retrospectively.
    """
    if period_date is None or not revisions:
        return base_rate, False, None

    matched: Optional[Dict[str, Any]] = None
    for rev in revisions:
        eff = _parse_iso_date(rev.get("effective_date"))
        if eff is not None and eff <= period_date:
            matched = rev
    if matched is None:
        return base_rate, False, None
    return _to_decimal(matched["annual_rate"], field_name="revision.annual_rate"), True, matched


def merge_payment_records(
    csv_payments: Iterable[Dict[str, Any]],
    db_payments: Iterable[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Merge CSV payment history with SQLite ledger payments, deduplicating by payment_id.

    SQLite records take precedence over CSV rows for the same payment_id so status
    updates (e.g., reversed, failed, pending) override static demonstration CSVs cleanly.
    """
    by_id: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []

    for src_name, records in (("csv", csv_payments), ("sqlite", db_payments)):
        for rec in records:
            pid = str(rec.get("payment_id") or "").strip()
            if not pid:
                continue
            merged = dict(rec)
            merged.setdefault("source", src_name)
            if pid not in by_id:
                order.append(pid)
            by_id[pid] = merged

    result = [by_id[pid] for pid in order]
    result.sort(
        key=lambda r: (
            int(r.get("period_number") or 0),
            str(r.get("due_date") or r.get("paid_date") or ""),
            str(r.get("payment_id") or ""),
        )
    )
    return result


def compute_authoritative_loan_progress(
    loan: Dict[str, Any],
    payment_records: Sequence[Dict[str, Any]],
    rate_revisions: Optional[Sequence[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Compute authoritative backend balance history and forward projections for one loan."""
    loan_id = str(loan["loan_id"])
    principal = _q2(_to_decimal(loan["principal"], field_name="principal"))
    base_rate = _to_decimal(loan["annual_rate"], field_name="annual_rate")
    term_months = max(1, int(loan["term_months"]))

    if loan.get("calculated_emi") is not None:
        scheduled_emi = _q2(_to_decimal(loan["calculated_emi"], field_name="calculated_emi"))
    else:
        scheduled_emi = _q2(
            _to_decimal(calculate_emi(str(principal), str(base_rate), term_months), field_name="emi")
        )

    # Sort verified rate revisions chronologically (never mutate caller's list)
    sorted_revisions: List[Dict[str, Any]] = sorted(
        [
            dict(rev)
            for rev in (rate_revisions or [])
            if str(rev.get("loan_id") or loan_id) == loan_id
            and _parse_iso_date(rev.get("effective_date")) is not None
            and rev.get("annual_rate") is not None
        ],
        key=lambda r: (str(r.get("effective_date"))[:10], str(r.get("revision_id") or "")),
    )

    # Filter & deduplicate payments strictly for this loan_id
    loan_payments_by_id: Dict[str, Dict[str, Any]] = {}
    for rec in payment_records:
        if str(rec.get("loan_id") or "") != loan_id:
            continue
        pid = str(rec.get("payment_id") or "").strip()
        if pid and pid not in loan_payments_by_id:
            loan_payments_by_id[pid] = dict(rec)

    ordered_payments = sorted(
        loan_payments_by_id.values(),
        key=lambda r: (
            int(r.get("period_number") or 0),
            str(r.get("due_date") or r.get("paid_date") or ""),
            str(r.get("payment_id") or ""),
        ),
    )

    # Group payments by period_number while keeping non-confirmed records visible
    by_period: Dict[int, List[Dict[str, Any]]] = {}
    max_recorded_period = 0
    for idx, rec in enumerate(ordered_payments, start=1):
        pnum = int(rec.get("period_number") or idx)
        if pnum < 1:
            pnum = idx
        by_period.setdefault(pnum, []).append(rec)
        if pnum > max_recorded_period:
            max_recorded_period = pnum

    opening_balance = principal
    paid_instalments = 0
    last_verified_period = 0
    last_verified_balance = principal
    current_rate = base_rate
    balance_status = "verified"
    is_paid_off = False
    missing_data: List[str] = []
    ledger_rows: List[Dict[str, Any]] = []
    recorded_points: List[Dict[str, Any]] = [
        {
            "period": 0,
            "balance": float(principal),
            "payment_id": None,
            "date": None,
            "type": "opening",
        }
    ]
    applied_revisions_seen: Dict[str, Dict[str, Any]] = {}

    for period in range(1, max_recorded_period + 1):
        period_recs = by_period.get(period, [])
        confirmed_recs: List[Dict[str, Any]] = []

        for rec in period_recs:
            norm_status = _normalize_payment_status(rec)
            if norm_status in CONFIRMED_PAYMENT_STATUSES:
                confirmed_recs.append(rec)
            else:
                # Pending / failed / reversed / cancelled records never reduce balance
                raw_amt = rec.get("amount_paid") if rec.get("amount_paid") is not None else rec.get("amount")
                amt_dec = _q2(_to_decimal(raw_amt, field_name="amount_paid")) if raw_amt is not None else Decimal("0.00")
                ledger_rows.append(
                    {
                        "payment_id": rec.get("payment_id"),
                        "loan_id": loan_id,
                        "period_number": period,
                        "due_date": rec.get("due_date"),
                        "paid_date": rec.get("paid_date"),
                        "scheduled_emi": float(rec.get("emi_amount") or rec.get("scheduled_emi") or scheduled_emi),
                        "emi_amount": float(rec.get("emi_amount") or rec.get("scheduled_emi") or scheduled_emi),
                        "amount_paid": float(amt_dec),
                        "on_time": rec.get("on_time"),
                        "applicable_annual_rate": None,
                        "interest_charged": None,
                        "principal_repaid": None,
                        "balance_after": None,
                        "status": norm_status,
                        "balance_status": "excluded_non_confirmed",
                        "payment_change_reason": rec.get("payment_change_reason"),
                        "payment_change_evidence": rec.get("payment_change_evidence"),
                    }
                )

        if is_paid_off:
            continue

        # Once a period has an unverified rate revision, do NOT fabricate later balances
        if balance_status == "incomplete_rate_history":
            for rec in confirmed_recs:
                paid_instalments += 1
                raw_amt = rec.get("amount_paid") if rec.get("amount_paid") is not None else rec.get("amount")
                amt_dec = _q2(_to_decimal(raw_amt, field_name="amount_paid"))
                ledger_rows.append(
                    {
                        "payment_id": rec.get("payment_id"),
                        "loan_id": loan_id,
                        "period_number": period,
                        "due_date": rec.get("due_date"),
                        "paid_date": rec.get("paid_date"),
                        "scheduled_emi": float(rec.get("emi_amount") or rec.get("scheduled_emi") or scheduled_emi),
                        "emi_amount": float(rec.get("emi_amount") or rec.get("scheduled_emi") or scheduled_emi),
                        "amount_paid": float(amt_dec),
                        "on_time": rec.get("on_time"),
                        "applicable_annual_rate": None,
                        "interest_charged": None,
                        "principal_repaid": None,
                        "balance_after": None,
                        "status": _normalize_payment_status(rec),
                        "balance_status": "pending_prior_rate_history",
                        "payment_change_reason": rec.get("payment_change_reason"),
                        "payment_change_evidence": rec.get("payment_change_evidence"),
                    }
                )
            continue

        # Missed period (no confirmed payment recorded): interest STILL accrues!
        if not confirmed_recs:
            period_date = _parse_iso_date(period_recs[0].get("due_date")) if period_recs else None
            if period_date is not None:
                app_rate, rev_applied, rev_row = _applicable_annual_rate(base_rate, sorted_revisions, period_date)
                if rev_applied and rev_row is not None:
                    applied_revisions_seen[str(rev_row.get("revision_id") or rev_row.get("effective_date"))] = rev_row
            else:
                app_rate = current_rate
            current_rate = app_rate
            monthly_rate = app_rate / HUNDRED / TWELVE
            interest_charged = _q2(opening_balance * monthly_rate)
            closing_balance = _q2(opening_balance + interest_charged)
            opening_balance = closing_balance
            last_verified_period = period
            last_verified_balance = closing_balance
            ledger_rows.append(
                {
                    "payment_id": None,
                    "loan_id": loan_id,
                    "period_number": period,
                    "due_date": period_recs[0].get("due_date") if period_recs else None,
                    "paid_date": None,
                    "scheduled_emi": float(scheduled_emi),
                    "emi_amount": float(scheduled_emi),
                    "amount_paid": 0.0,
                    "on_time": False,
                    "applicable_annual_rate": float(app_rate),
                    "interest_charged": float(interest_charged),
                    "principal_repaid": float(-interest_charged),
                    "balance_after": float(closing_balance),
                    "status": "missed",
                    "balance_status": "verified",
                    "payment_change_reason": None,
                    "payment_change_evidence": None,
                }
            )
            recorded_points.append(
                {
                    "period": period,
                    "balance": float(closing_balance),
                    "payment_id": None,
                    "date": period_recs[0].get("due_date") if period_recs else None,
                    "type": "missed",
                }
            )
            continue

        # Process confirmed payment(s) for this period
        for pay_idx, rec in enumerate(confirmed_recs):
            paid_instalments += 1
            raw_amt = rec.get("amount_paid") if rec.get("amount_paid") is not None else rec.get("amount")
            payment_amount = _q2(_to_decimal(raw_amt, field_name="amount_paid"))
            period_date = _parse_iso_date(rec.get("due_date") or rec.get("paid_date"))
            app_rate, rev_applied, rev_row = _applicable_annual_rate(base_rate, sorted_revisions, period_date)
            reason = rec.get("payment_change_reason")

            # If payment explicitly indicates an interest-rate revision but NO dated revision
            # record exists in the database for this period, refuse to invent a rate or balance.
            if _is_rate_revision_reason(reason) and not rev_applied:
                balance_status = "incomplete_rate_history"
                missing_data.append(
                    f"Revised annual interest rate and effective date missing for period {period} "
                    f"({rec.get('payment_id')}: {reason})."
                )
                ledger_rows.append(
                    {
                        "payment_id": rec.get("payment_id"),
                        "loan_id": loan_id,
                        "period_number": period,
                        "due_date": rec.get("due_date"),
                        "paid_date": rec.get("paid_date"),
                        "scheduled_emi": float(rec.get("emi_amount") or rec.get("scheduled_emi") or scheduled_emi),
                        "emi_amount": float(rec.get("emi_amount") or rec.get("scheduled_emi") or scheduled_emi),
                        "amount_paid": float(payment_amount),
                        "on_time": rec.get("on_time"),
                        "applicable_annual_rate": None,
                        "interest_charged": None,
                        "principal_repaid": None,
                        "balance_after": None,
                        "status": _normalize_payment_status(rec),
                        "balance_status": "missing_rate_revision",
                        "payment_change_reason": reason,
                        "payment_change_evidence": rec.get("payment_change_evidence"),
                    }
                )
                continue

            if rev_applied and rev_row is not None:
                applied_revisions_seen[str(rev_row.get("revision_id") or rev_row.get("effective_date"))] = rev_row
            current_rate = app_rate
            monthly_rate = app_rate / HUNDRED / TWELVE

            # Charge period interest once per billing period (extra same-period payments reduce principal directly)
            if pay_idx == 0:
                interest_charged = _q2(opening_balance * monthly_rate)
            else:
                interest_charged = Decimal("0.00")

            principal_repaid = _q2(payment_amount - interest_charged)
            closing_balance = _q2(opening_balance + interest_charged - payment_amount)

            if closing_balance <= Decimal("0.00"):
                principal_repaid = opening_balance
                closing_balance = Decimal("0.00")
                is_paid_off = True

            opening_balance = closing_balance
            last_verified_period = period
            last_verified_balance = closing_balance

            ledger_rows.append(
                {
                    "payment_id": rec.get("payment_id"),
                    "loan_id": loan_id,
                    "period_number": period,
                    "due_date": rec.get("due_date"),
                    "paid_date": rec.get("paid_date"),
                    "scheduled_emi": float(rec.get("emi_amount") or rec.get("scheduled_emi") or scheduled_emi),
                    "emi_amount": float(rec.get("emi_amount") or rec.get("scheduled_emi") or scheduled_emi),
                    "amount_paid": float(payment_amount),
                    "on_time": rec.get("on_time"),
                    "applicable_annual_rate": float(app_rate),
                    "interest_charged": float(interest_charged),
                    "principal_repaid": float(principal_repaid),
                    "balance_after": float(closing_balance),
                    "status": _normalize_payment_status(rec),
                    "balance_status": "verified",
                    "payment_change_reason": reason,
                    "payment_change_evidence": rec.get("payment_change_evidence"),
                }
            )
            recorded_points.append(
                {
                    "period": period,
                    "balance": float(closing_balance),
                    "payment_id": rec.get("payment_id"),
                    "date": rec.get("paid_date") or rec.get("due_date"),
                    "type": "recorded",
                }
            )

            if is_paid_off:
                break

    if is_paid_off and balance_status == "verified":
        balance_status = "paid_off"

    # Build forward projected schedule ONLY when balance history is verified and loan is still active
    projected_points: List[Dict[str, Any]] = []
    if balance_status == "verified" and last_verified_balance > Decimal("0.00") and last_verified_period < term_months:
        proj_balance = last_verified_balance
        proj_monthly_rate = current_rate / HUNDRED / TWELVE
        remaining_months = term_months - last_verified_period
        # Recompute remaining EMI if a verified rate revision or payment variation altered the balance
        if applied_revisions_seen or remaining_months <= 0:
            proj_emi = _q2(
                _to_decimal(calculate_emi(str(proj_balance), str(current_rate), remaining_months), field_name="proj_emi")
            )
        else:
            proj_emi = scheduled_emi

        projected_points.append({"period": last_verified_period, "balance": float(proj_balance), "type": "anchor"})
        for p in range(last_verified_period + 1, term_months + 1):
            p_interest = _q2(proj_balance * proj_monthly_rate)
            if proj_emi >= proj_balance + p_interest or p == term_months:
                proj_balance = Decimal("0.00")
            else:
                proj_balance = _q2(proj_balance + p_interest - proj_emi)
            projected_points.append({"period": p, "balance": float(proj_balance), "type": "projected"})
            if proj_balance == Decimal("0.00"):
                break

    return {
        "loan_id": loan_id,
        "principal": float(principal),
        "original_annual_rate": float(base_rate),
        "applicable_annual_rate": float(current_rate),
        "term_months": term_months,
        "emi": float(scheduled_emi),
        "next_due_date": loan.get("original_due_date"),
        "paid_instalments": paid_instalments,
        "balance_status": balance_status,
        "current_balance": float(last_verified_balance) if balance_status in ("verified", "paid_off") else None,
        "last_verified_balance": float(last_verified_balance),
        "last_verified_period": last_verified_period,
        "is_paid_off": is_paid_off,
        "missing_data": missing_data,
        "applied_rate_revisions": list(applied_revisions_seen.values()),
        "payment_history": ledger_rows,
        "recorded_balance_points": recorded_points,
        "projected_balance_points": projected_points,
    }
