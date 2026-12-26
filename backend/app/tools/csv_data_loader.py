from __future__ import annotations

import math
import threading
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CSV_DIR = PROJECT_ROOT / "backend" / "data" / "csv"

REQUIRED_HEADERS: Dict[str, List[str]] = {
    "customers.csv": [
        "customer_id",
        "full_name",
        "email",
        "phone",
        "employment_type",
        "annual_income",
        "city",
        "created_date",
    ],
    "loans.csv": [
        "loan_id",
        "customer_id",
        "loan_type",
        "principal",
        "annual_rate",
        "term_months",
        "stated_emi",
        "age_months",
        "on_time_emi_count",
        "dti_ratio",
        "payment_extensions_last_12m",
        "has_continuous_payment_history",
        "consecutive_deferred",
        "total_deferrals",
        "last_payment_date_change_monthsago",
        "original_due_date",
        "total_payment_date_changes",
        "is_secured",
        "status",
    ],
    "payment_history.csv": [
        "payment_id",
        "loan_id",
        "customer_id",
        "period_number",
        "due_date",
        "paid_date",
        "emi_amount",
        "amount_paid",
        "on_time",
        "payment_change_reason",
        "payment_change_evidence",
    ],
    "document_submissions.csv": [
        "document_id",
        "customer_id",
        "loan_id",
        "document_category",
        "submission_date",
        "expiry_date",
        "verification_status",
    ],
}

_TABLE_CACHE: Dict[Path, Tuple[Tuple[float, ...], Dict[str, pd.DataFrame]]] = {}
_CACHE_LOCK = threading.RLock()


class CSVDataError(Exception):
    """Raised when synthetic CSV datasets are missing or fail schema validation."""


def clear_csv_cache() -> None:
    with _CACHE_LOCK:
        _TABLE_CACHE.clear()


def _resolve_dir(csv_dir: Optional[Path] = None) -> Path:
    target = Path(csv_dir) if csv_dir else DEFAULT_CSV_DIR
    if not target.is_absolute():
        target = (PROJECT_ROOT / target).resolve()
    return target


def _clean_str(val: Any) -> Optional[str]:
    if val is None:
        return None
    if isinstance(val, float) and math.isnan(val):
        return None
    s = str(val).strip()
    return s if s else None


def _parse_optional_float(val: Any) -> Optional[float]:
    s = _clean_str(val)
    if s is None:
        return None
    try:
        num = float(s)
        return num if math.isfinite(num) else None
    except ValueError:
        return None


def _parse_optional_int(val: Any) -> Optional[int]:
    f = _parse_optional_float(val)
    if f is None:
        return None
    return int(f) if float(int(f)) == f else None


def _parse_optional_bool(val: Any) -> Optional[bool]:
    s = _clean_str(val)
    if s is None:
        return None
    low = s.lower()
    if low in ("true", "1", "yes"):
        return True
    if low in ("false", "0", "no"):
        return False
    return None


def _is_valid_iso_date(val: Any) -> bool:
    s = _clean_str(val)
    if s is None:
        return False
    try:
        date.fromisoformat(s)
        return True
    except ValueError:
        return False


def _load_raw_tables(csv_dir: Optional[Path] = None) -> Dict[str, pd.DataFrame]:
    base = _resolve_dir(csv_dir)
    paths = [base / fname for fname in REQUIRED_HEADERS]
    for p in paths:
        if not p.exists():
            raise CSVDataError(f"Required CSV dataset not found: {p}")

    mtimes = tuple(p.stat().st_mtime for p in paths)
    with _CACHE_LOCK:
        cached = _TABLE_CACHE.get(base)
        if cached is not None and cached[0] == mtimes:
            return cached[1]

        tables: Dict[str, pd.DataFrame] = {}
        for fname in REQUIRED_HEADERS:
            df = pd.read_csv(base / fname, dtype=str, keep_default_na=False)
            tables[fname] = df
        _TABLE_CACHE[base] = (mtimes, tables)
        return tables


def validate_csv_datasets(csv_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Validate all four synthetic CSV files for headers, uniqueness, FKs, types, and dates."""
    errors: List[str] = []
    counts: Dict[str, int] = {}
    try:
        tables = _load_raw_tables(csv_dir)
    except CSVDataError as exc:
        return {"valid": False, "counts": counts, "errors": [str(exc)]}

    for fname, req_cols in REQUIRED_HEADERS.items():
        df = tables[fname]
        counts[fname] = int(len(df))
        missing_cols = [c for c in req_cols if c not in df.columns]
        if missing_cols:
            errors.append(f"{fname}: missing columns {missing_cols}")

    if errors:
        return {"valid": False, "counts": counts, "errors": errors}

    cust_df = tables["customers.csv"]
    loan_df = tables["loans.csv"]
    pay_df = tables["payment_history.csv"]
    doc_df = tables["document_submissions.csv"]

    # Primary key uniqueness
    for fname, df, pk in [
        ("customers.csv", cust_df, "customer_id"),
        ("loans.csv", loan_df, "loan_id"),
        ("payment_history.csv", pay_df, "payment_id"),
        ("document_submissions.csv", doc_df, "document_id"),
    ]:
        vals = [v for v in (_clean_str(x) for x in df[pk]) if v is not None]
        if len(vals) != len(df):
            errors.append(f"{fname}: blank values in primary key '{pk}'")
        if len(set(vals)) != len(vals):
            errors.append(f"{fname}: duplicate values in primary key '{pk}'")

    customer_ids = set(cust_df["customer_id"].astype(str).str.strip())
    loan_to_customer: Dict[str, str] = {}
    for _, row in loan_df.iterrows():
        lid = _clean_str(row["loan_id"]) or ""
        cid = _clean_str(row["customer_id"]) or ""
        if cid not in customer_ids:
            errors.append(f"loans.csv: loan '{lid}' references unknown customer_id '{cid}'")
        loan_to_customer[lid] = cid

        for num_field in ("principal", "annual_rate", "stated_emi"):
            v = _parse_optional_float(row[num_field])
            if v is None or v < 0:
                errors.append(f"loans.csv: invalid {num_field} for '{lid}': {row[num_field]!r}")
        for int_field in ("term_months", "age_months", "on_time_emi_count", "payment_extensions_last_12m", "consecutive_deferred", "total_deferrals", "total_payment_date_changes"):
            iv = _parse_optional_int(row[int_field])
            if iv is None or iv < 0 or (int_field == "term_months" and iv <= 0):
                errors.append(f"loans.csv: invalid {int_field} for '{lid}': {row[int_field]!r}")
        if _clean_str(row["dti_ratio"]) is not None and _parse_optional_float(row["dti_ratio"]) is None:
            errors.append(f"loans.csv: invalid dti_ratio for '{lid}'")
        if _clean_str(row["has_continuous_payment_history"]) is not None and _parse_optional_bool(row["has_continuous_payment_history"]) is None:
            errors.append(f"loans.csv: invalid has_continuous_payment_history for '{lid}'")
        if _parse_optional_bool(row["is_secured"]) is None:
            errors.append(f"loans.csv: invalid is_secured for '{lid}'")
        if not _is_valid_iso_date(row["original_due_date"]):
            errors.append(f"loans.csv: invalid original_due_date for '{lid}'")

    # Customers validation
    for _, row in cust_df.iterrows():
        cid = _clean_str(row["customer_id"]) or ""
        if not _clean_str(row["full_name"]):
            errors.append(f"customers.csv: missing full_name for '{cid}'")
        if not _is_valid_iso_date(row["created_date"]):
            errors.append(f"customers.csv: invalid created_date for '{cid}'")
        inc = _parse_optional_float(row["annual_income"])
        if inc is None or inc < 0:
            errors.append(f"customers.csv: invalid annual_income for '{cid}'")

    # Payment history FK & type checks
    for _, row in pay_df.iterrows():
        pid = _clean_str(row["payment_id"]) or ""
        lid = _clean_str(row["loan_id"]) or ""
        cid = _clean_str(row["customer_id"]) or ""
        if lid not in loan_to_customer:
            errors.append(f"payment_history.csv: '{pid}' references unknown loan_id '{lid}'")
        elif loan_to_customer[lid] != cid:
            errors.append(f"payment_history.csv: '{pid}' customer_id '{cid}' does not own loan '{lid}'")
        if not _is_valid_iso_date(row["due_date"]):
            errors.append(f"payment_history.csv: invalid due_date on '{pid}'")
        if _clean_str(row["paid_date"]) is not None and not _is_valid_iso_date(row["paid_date"]):
            errors.append(f"payment_history.csv: invalid paid_date on '{pid}'")
        if _parse_optional_float(row["emi_amount"]) is None or _parse_optional_float(row["amount_paid"]) is None:
            errors.append(f"payment_history.csv: invalid numeric amount on '{pid}'")
        if _parse_optional_bool(row["on_time"]) is None:
            errors.append(f"payment_history.csv: invalid on_time boolean on '{pid}'")
        if _clean_str(row["payment_change_evidence"]) is not None and _parse_optional_bool(row["payment_change_evidence"]) is None:
            errors.append(f"payment_history.csv: invalid payment_change_evidence boolean on '{pid}'")

    # Document submissions FK & date checks
    for _, row in doc_df.iterrows():
        did = _clean_str(row["document_id"]) or ""
        cid = _clean_str(row["customer_id"]) or ""
        lid = _clean_str(row["loan_id"]) or ""
        if cid not in customer_ids:
            errors.append(f"document_submissions.csv: '{did}' unknown customer_id '{cid}'")
        if lid not in loan_to_customer:
            errors.append(f"document_submissions.csv: '{did}' unknown loan_id '{lid}'")
        elif loan_to_customer[lid] != cid:
            errors.append(f"document_submissions.csv: '{did}' customer_id '{cid}' does not match loan '{lid}'")
        if not _is_valid_iso_date(row["submission_date"]) or not _is_valid_iso_date(row["expiry_date"]):
            errors.append(f"document_submissions.csv: invalid dates on '{did}'")

    return {"valid": len(errors) == 0, "counts": counts, "errors": errors}


def _row_to_customer(row: pd.Series) -> Dict[str, Any]:
    return {
        "customer_id": _clean_str(row["customer_id"]),
        "full_name": _clean_str(row["full_name"]),
        "email": _clean_str(row["email"]),
        "phone": _clean_str(row["phone"]),
        "employment_type": _clean_str(row["employment_type"]),
        "annual_income": _parse_optional_float(row["annual_income"]),
        "city": _clean_str(row["city"]),
        "created_date": _clean_str(row["created_date"]),
    }


def _row_to_loan(row: pd.Series) -> Dict[str, Any]:
    return {
        "loan_id": _clean_str(row["loan_id"]),
        "customer_id": _clean_str(row["customer_id"]),
        "loan_type": _clean_str(row["loan_type"]),
        "principal": _parse_optional_float(row["principal"]),
        "annual_rate": _parse_optional_float(row["annual_rate"]),
        "term_months": _parse_optional_int(row["term_months"]),
        "stated_emi": _parse_optional_float(row["stated_emi"]),
        "age_months": _parse_optional_int(row["age_months"]),
        "on_time_emi_count": _parse_optional_int(row["on_time_emi_count"]),
        "dti_ratio": _parse_optional_float(row["dti_ratio"]),
        "payment_extensions_last_12m": _parse_optional_int(row["payment_extensions_last_12m"]),
        "has_continuous_payment_history": _parse_optional_bool(row["has_continuous_payment_history"]),
        "consecutive_deferred": _parse_optional_int(row["consecutive_deferred"]),
        "total_deferrals": _parse_optional_int(row["total_deferrals"]),
        "last_payment_date_change_monthsago": _parse_optional_int(row["last_payment_date_change_monthsago"]),
        "original_due_date": _clean_str(row["original_due_date"]),
        "total_payment_date_changes": _parse_optional_int(row["total_payment_date_changes"]),
        "is_secured": _parse_optional_bool(row["is_secured"]),
        "status": _clean_str(row["status"]),
    }


def _row_to_payment(row: pd.Series) -> Dict[str, Any]:
    return {
        "payment_id": _clean_str(row["payment_id"]),
        "loan_id": _clean_str(row["loan_id"]),
        "customer_id": _clean_str(row["customer_id"]),
        "period_number": _parse_optional_int(row["period_number"]),
        "due_date": _clean_str(row["due_date"]),
        "paid_date": _clean_str(row["paid_date"]),
        "emi_amount": _parse_optional_float(row["emi_amount"]),
        "amount": _parse_optional_float(row["amount_paid"]),
        "amount_paid": _parse_optional_float(row["amount_paid"]),
        "on_time": _parse_optional_bool(row["on_time"]),
        "payment_change_reason": _clean_str(row["payment_change_reason"]),
        "payment_change_evidence": _parse_optional_bool(row["payment_change_evidence"]),
    }


def _row_to_document(row: pd.Series, reference_date: Optional[date] = None) -> Dict[str, Any]:
    ref_day = reference_date or date.today()
    sub_str = _clean_str(row["submission_date"])
    exp_str = _clean_str(row["expiry_date"])
    raw_status = (_clean_str(row["verification_status"]) or "pending").lower()

    is_expired = raw_status == "expired"
    if sub_str and _is_valid_iso_date(sub_str):
        sub_dt = date.fromisoformat(sub_str)
        # Policy rule: expired documents (older than 6 months / ~180 days) require resubmission
        if (ref_day - sub_dt) > timedelta(days=180):
            is_expired = True
    if exp_str and _is_valid_iso_date(exp_str) and date.fromisoformat(exp_str) < ref_day:
        is_expired = True

    effective_status = "expired" if is_expired else raw_status
    return {
        "document_id": _clean_str(row["document_id"]),
        "customer_id": _clean_str(row["customer_id"]),
        "loan_id": _clean_str(row["loan_id"]),
        "document_category": _clean_str(row["document_category"]),
        "submission_date": sub_str,
        "expiry_date": exp_str,
        "verification_status": effective_status,
        "verified": effective_status == "verified",
        "expired": is_expired,
    }


def get_customer(customer_id: str, csv_dir: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    cid = _clean_str(customer_id)
    if not cid:
        return None
    df = _load_raw_tables(csv_dir)["customers.csv"]
    matched = df[df["customer_id"].astype(str).str.strip() == cid]
    if matched.empty:
        return None
    return _row_to_customer(matched.iloc[0])


def get_customer_loans(customer_id: str, csv_dir: Optional[Path] = None) -> List[Dict[str, Any]]:
    cid = _clean_str(customer_id)
    if not cid:
        return []
    df = _load_raw_tables(csv_dir)["loans.csv"]
    matched = df[df["customer_id"].astype(str).str.strip() == cid]
    return [_row_to_loan(row) for _, row in matched.iterrows()]


def get_loan(
    loan_id: str,
    customer_id: Optional[str] = None,
    csv_dir: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    lid = _clean_str(loan_id)
    if not lid:
        return None
    df = _load_raw_tables(csv_dir)["loans.csv"]
    matched = df[df["loan_id"].astype(str).str.strip() == lid]
    if matched.empty:
        return None
    loan = _row_to_loan(matched.iloc[0])
    if customer_id is not None and loan["customer_id"] != _clean_str(customer_id):
        # Never leak another customer's loan record
        return None
    return loan


def get_payment_history(
    loan_id: str,
    customer_id: Optional[str] = None,
    csv_dir: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    lid = _clean_str(loan_id)
    if not lid:
        return []
    df = _load_raw_tables(csv_dir)["payment_history.csv"]
    matched = df[df["loan_id"].astype(str).str.strip() == lid]
    if customer_id is not None:
        cid = _clean_str(customer_id)
        matched = matched[matched["customer_id"].astype(str).str.strip() == cid]
    records = [_row_to_payment(row) for _, row in matched.iterrows()]
    records.sort(key=lambda r: (r["period_number"] or 0, r["due_date"] or ""))
    return records


def get_document_submissions(
    customer_id: str,
    loan_id: Optional[str] = None,
    csv_dir: Optional[Path] = None,
    reference_date: Optional[date] = None,
) -> List[Dict[str, Any]]:
    cid = _clean_str(customer_id)
    if not cid:
        return []
    df = _load_raw_tables(csv_dir)["document_submissions.csv"]
    matched = df[df["customer_id"].astype(str).str.strip() == cid]
    if loan_id is not None:
        lid = _clean_str(loan_id)
        matched = matched[matched["loan_id"].astype(str).str.strip() == lid]
    return [_row_to_document(row, reference_date=reference_date) for _, row in matched.iterrows()]


def get_document_by_id(
    document_id: str,
    csv_dir: Optional[Path] = None,
    reference_date: Optional[date] = None,
) -> Optional[Dict[str, Any]]:
    did = _clean_str(document_id)
    if not did:
        return None
    df = _load_raw_tables(csv_dir)["document_submissions.csv"]
    matched = df[df["document_id"].astype(str).str.strip() == did]
    if matched.empty:
        return None
    return _row_to_document(matched.iloc[0], reference_date=reference_date)
