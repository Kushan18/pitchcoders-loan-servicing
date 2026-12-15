from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Optional

from backend.app.tools import csv_data_loader

POLICY_DOCUMENT_CATEGORIES: List[Dict[str, Any]] = [
    {
        "category": "Customer ID proof",
        "applicability": "conditional_example",
        "description": "Aadhaar/PAN card copy (fictional example in policy, not universal).",
    },
    {
        "category": "Address proof",
        "applicability": "listed",
        "description": "Utility bill or bank statement.",
    },
    {
        "category": "Latest 3 months salary slips",
        "applicability": "conditional_by_employment_type",
        "description": "Not universal for self-employed customers.",
    },
    {
        "category": "Form 16 / IT return acknowledgment",
        "applicability": "listed",
        "description": "Tax filing / IT return acknowledgment.",
    },
    {
        "category": "Bank statement showing income flow",
        "applicability": "listed",
        "description": "Recent bank statement showing regular income.",
    },
    {
        "category": "Current loan statement",
        "applicability": "listed",
        "description": "Current loan account statement.",
    },
    {
        "category": "EMI payment history",
        "applicability": "listed",
        "description": "Statement of EMI payments.",
    },
    {
        "category": "Property documents",
        "applicability": "conditional_if_secured",
        "description": "Required only if the loan is secured.",
    },
    {
        "category": "Valuation report",
        "applicability": "conditional_if_required",
        "description": "Required only if valuation is applicable.",
    },
]


# ---------------------------------------------------------------------------
# Document status check
# ---------------------------------------------------------------------------

def check_document_status(document_id: str, reference_date: Optional[date] = None) -> dict:
    """Check the verification and expiry status of a submitted document in CSV storage."""
    if not isinstance(document_id, str) or not document_id.strip():
        return {
            "document_id": document_id,
            "found": False,
            "status": "missing_input",
            "received_date": None,
            "verified": None,
            "expired": None,
            "message": "document_id is required.",
        }

    try:
        doc = csv_data_loader.get_document_by_id(document_id.strip(), reference_date=reference_date)
    except FileNotFoundError as exc:
        return {
            "document_id": document_id,
            "found": False,
            "status": "csv_unavailable",
            "received_date": None,
            "verified": None,
            "expired": None,
            "message": str(exc),
        }

    if doc is None:
        return {
            "document_id": document_id,
            "found": False,
            "status": "not_found",
            "received_date": None,
            "verified": None,
            "expired": None,
            "message": f"Document '{document_id}' was not found in document_submissions.csv.",
        }

    return {
        "document_id": doc["document_id"],
        "customer_id": doc["customer_id"],
        "loan_id": doc["loan_id"],
        "document_category": doc["document_category"],
        "found": True,
        "status": doc["verification_status"],
        "received_date": doc["submission_date"],
        "expiry_date": doc["expiry_date"],
        "verified": doc["verified"],
        "expired": doc["expired"],
        "message": (
            "Expired documents older than 6 months require resubmission."
            if doc["expired"]
            else f"Document status retrieved from document_submissions.csv ({doc['verification_status']})."
        ),
    }


# ---------------------------------------------------------------------------
# Document checklist generation
# ---------------------------------------------------------------------------

def generate_document_checklist(
    request_type: str,
    employment_type: Optional[str] = None,
    is_secured: Optional[bool] = None,
) -> list:
    """Generate policy-grounded document categories with request/account applicability."""
    items: List[Dict[str, Any]] = []
    for idx, spec in enumerate(POLICY_DOCUMENT_CATEGORIES, start=1):
        cat = spec["category"]
        required = True
        note = spec["description"]
        if cat == "Latest 3 months salary slips" and employment_type == "self_employed":
            required = False
            note += " Marked conditional/not required for self-employed profile."
        elif cat == "Property documents" and is_secured is False:
            required = False
            note += " Loan is unsecured."
        elif cat == "Valuation report" and is_secured is False:
            required = False
            note += " Valuation typically not needed for unsecured loans."

        items.append({
            "doc_id": f"DOC-CAT-{idx:02d}",
            "doc_name": cat,
            "category": cat,
            "applicability": spec["applicability"],
            "request_type": request_type,
            "required": required,
            "message": note,
        })
    return items


# ---------------------------------------------------------------------------
# Document submission verification
# ---------------------------------------------------------------------------

def verify_submission(
    customer_id: str,
    required_docs: Optional[List[str]] = None,
    loan_id: Optional[str] = None,
    reference_date: Optional[date] = None,
) -> dict:
    """Verify submitted/verified/expired/missing documents for a customer from CSV."""
    target_categories = (
        list(required_docs)
        if required_docs
        else [spec["category"] for spec in POLICY_DOCUMENT_CATEGORIES]
    )
    clean_customer_id = customer_id.strip() if isinstance(customer_id, str) else ""
    if not clean_customer_id:
        return {
            "customer_id": customer_id,
            "loan_id": loan_id,
            "records_available": False,
            "submitted": [],
            "verified": [],
            "pending": [],
            "rejected": [],
            "expired": [],
            "missing": target_categories,
            "category_status": {},
            "message": "customer_id is required.",
        }

    try:
        customer = csv_data_loader.get_customer(clean_customer_id)
        docs = csv_data_loader.get_document_submissions(
            clean_customer_id,
            loan_id=loan_id,
            reference_date=reference_date,
        )
    except FileNotFoundError as exc:
        return {
            "customer_id": clean_customer_id,
            "loan_id": loan_id,
            "records_available": False,
            "submitted": [],
            "verified": [],
            "pending": [],
            "rejected": [],
            "expired": [],
            "missing": target_categories,
            "category_status": {},
            "message": str(exc),
        }

    if customer is None and not docs:
        return {
            "customer_id": clean_customer_id,
            "loan_id": loan_id,
            "records_available": False,
            "submitted": [],
            "verified": [],
            "pending": [],
            "rejected": [],
            "expired": [],
            "missing": target_categories,
            "category_status": {},
            "message": f"No customer or document submission records found for '{clean_customer_id}'.",
        }

    # Pick most recent record per category if duplicates exist
    by_category: Dict[str, Dict[str, Any]] = {}
    for rec in docs:
        cat = rec.get("document_category") or ""
        if cat not in by_category:
            by_category[cat] = rec
        else:
            prev_dt = by_category[cat].get("submission_date") or ""
            curr_dt = rec.get("submission_date") or ""
            if curr_dt >= prev_dt:
                by_category[cat] = rec

    submitted: List[str] = []
    verified: List[str] = []
    pending: List[str] = []
    rejected: List[str] = []
    expired: List[str] = []
    missing: List[str] = []
    category_status: Dict[str, Dict[str, Any]] = {}

    for cat in target_categories:
        rec = by_category.get(cat)
        if rec is None:
            missing.append(cat)
            category_status[cat] = {
                "submitted": False,
                "verified": False,
                "status": "missing",
                "document_id": None,
                "submission_date": None,
                "expiry_date": None,
                "reason": "No submission found in document_submissions.csv.",
            }
            continue

        submitted.append(cat)
        eff = rec["verification_status"]
        if eff == "verified":
            verified.append(cat)
        elif eff == "pending":
            pending.append(cat)
        elif eff == "rejected":
            rejected.append(cat)
        elif eff == "expired":
            expired.append(cat)

        category_status[cat] = {
            "submitted": True,
            "verified": eff == "verified",
            "status": eff,
            "document_id": rec.get("document_id"),
            "submission_date": rec.get("submission_date"),
            "expiry_date": rec.get("expiry_date"),
            "reason": (
                "Expired document (>6 months old or past expiry date); resubmission required."
                if eff == "expired"
                else f"Submission status in document_submissions.csv: {eff}."
            ),
        }

    return {
        "customer_id": clean_customer_id,
        "loan_id": loan_id,
        "records_available": True,
        "submitted": submitted,
        "verified": verified,
        "pending": pending,
        "rejected": rejected,
        "expired": expired,
        "missing": missing,
        "documents": docs,
        "category_status": category_status,
        "message": (
            f"Evaluated {len(target_categories)} policy categories from document_submissions.csv: "
            f"{len(verified)} verified, {len(pending)} pending, {len(expired)} expired, "
            f"{len(rejected)} rejected, {len(missing)} missing."
        ),
    }
