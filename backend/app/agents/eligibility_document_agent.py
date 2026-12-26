from __future__ import annotations

import sys
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

from backend.app.agents.account_investigator import investigate_request
from backend.app.agents.policy_agent import retrieve_policy as policy_retrieve_policy
from backend.app.tools import document_tool

VALID_REQUEST_TYPES = [
    "payment_change",
    "payment_deferral",
    "payment_date_change",
    "loan_modification",
    "documents_needed",
]

# ---------------------------------------------------------------------------
# Policy evidence citations — exact PDF filename, page, and verbatim passage
# ---------------------------------------------------------------------------

# loan_modification_policy.pdf, Page 1
LOAN_MOD_AGE_CITATION = {
    "filename": "loan_modification_policy.pdf",
    "page": 1,
    "passage": "Loan must be ≥ 12 months old (fictional assumption)",
}
LOAN_MOD_ON_TIME_EMI_CITATION = {
    "filename": "loan_modification_policy.pdf",
    "page": 1,
    "passage": "Customer must have made ≥ 12 on-time EMI payments (fictional assumption)",
}
LOAN_MOD_DTI_CITATION = {
    "filename": "loan_modification_policy.pdf",
    "page": 1,
    "passage": "Debt-to-Income ratio ≤ 50% (fictional threshold – not a universal requirement)",
}
LOAN_MOD_PAYMENT_EXT_CITATION = {
    "filename": "loan_modification_policy.pdf",
    "page": 1,
    "passage": "No more than 2 payment extensions in the last 12 months (fictional assumption)",
}

# deferral_policy.pdf, Page 1
DEFERRAL_CONSECUTIVE_CITATION = {
    "filename": "deferral_policy.pdf",
    "page": 1,
    "passage": "Maximum 3 consecutive monthly EMI payments can be deferred (fictional assumption)",
}
DEFERRAL_CONTINUOUS_CITATION = {
    "filename": "deferral_policy.pdf",
    "page": 1,
    "passage": "Customer must have continuous payment history (fictional assumption – not a universal requirement)",
}
DEFERRAL_EMI_TREATMENT_CITATION = {
    "filename": "deferral_policy.pdf",
    "page": 1,
    "passage": "Deferred EMI(s) will be added to the loan principal at term end (fictional assumption)",
}
DEFERRAL_INTEREST_CITATION = {
    "filename": "deferral_policy.pdf",
    "page": 1,
    "passage": "Interest continues to accrue on deferred amounts (fictional assumption)",
}
DEFERRAL_MAX_TOTAL_CITATION = {
    "filename": "deferral_policy.pdf",
    "page": 1,
    "passage": "Maximum 2 deferrals allowed per loan term (fictional assumption)",
}

# payment_date_change_policy.pdf, Page 1
PDC_FREQUENCY_CITATION = {
    "filename": "payment_date_change_policy.pdf",
    "page": 1,
    "passage": "Payment date can be changed once every 6 months (fictional frequency assumption)",
}
PDC_NEW_DATE_CITATION = {
    "filename": "payment_date_change_policy.pdf",
    "page": 1,
    "passage": "New date must be at least 15 days after the original due date (fictional rule, not regulatory)",
}
PDC_REQUEST_CITATION = {
    "filename": "payment_date_change_policy.pdf",
    "page": 1,
    "passage": "Change must be requested at least 5 business days before the due date (fictional timeline assumption)",
}
PDC_MAX_CHANGES_CITATION = {
    "filename": "payment_date_change_policy.pdf",
    "page": 1,
    "passage": "Maximum 3 date changes allowed per loan term (fictional assumption)",
}

# payment_change_explanations.pdf, Page 1
PCE_DOC_EVIDENCE_CITATION = {
    "filename": "payment_change_explanations.pdf",
    "page": 1,
    "passage": "Each reason must be supported by documentary evidence (fictional requirement)",
}
PCE_CALC_DERIVATION_CITATION = {
    "filename": "payment_change_explanations.pdf",
    "page": 1,
    "passage": "Calculation must show how the new EMI is derived (fictional process)",
}
PCE_POLICY_REF_CITATION = {
    "filename": "payment_change_explanations.pdf",
    "page": 1,
    "passage": "Policy references must be cited for each condition (fictional requirement)",
}
PCE_ADVANCE_NOTICE_CITATION = {
    "filename": "payment_change_explanations.pdf",
    "page": 1,
    "passage": "Customer must be informed of any change at least 15 days in advance (fictional assumption – not regulatory)",
}
PCE_BANKING_COMPLIANCE_CITATION = {
    "filename": "payment_change_explanations.pdf",
    "page": 1,
    "passage": "All changes must comply with applicable banking regulations (fictional – not actual regulations)",
}

# required_documents_policy.pdf, Page 1 — document categories (for checklist)
DOC_CUSTOMER_ID_CITATION = {
    "filename": "required_documents_policy.pdf",
    "page": 1,
    "passage": "Customer ID proof (Aadhaar/PAN card copy) – FICTIONAL EXAMPLE, not universal requirement",
}
DOC_ADDRESS_PROOF_CITATION = {
    "filename": "required_documents_policy.pdf",
    "page": 1,
    "passage": "Address proof (utility bill, bank statement)",
}
DOC_SALARY_SLIPS_CITATION = {
    "filename": "required_documents_policy.pdf",
    "page": 1,
    "passage": "Latest 3 months salary slips (fictional list – not universal for self-employed)",
}
DOC_FORM_16_CITATION = {
    "filename": "required_documents_policy.pdf",
    "page": 1,
    "passage": "Form 16 / IT return acknowledgment (fictional list)",
}
DOC_BANK_STATEMENT_CITATION = {
    "filename": "required_documents_policy.pdf",
    "page": 1,
    "passage": "Bank statement showing income flow (fictional list)",
}
DOC_LOAN_STATEMENT_CITATION = {
    "filename": "required_documents_policy.pdf",
    "page": 1,
    "passage": "Current loan statement (fictional list)",
}
DOC_EMI_HISTORY_CITATION = {
    "filename": "required_documents_policy.pdf",
    "page": 1,
    "passage": "EMI payment history (fictional list)",
}
DOC_PROPERTY_DOCS_CITATION = {
    "filename": "required_documents_policy.pdf",
    "page": 1,
    "passage": "Property documents (if loan secured) (fictional – only if secured)",
}
DOC_VALUATION_REPORT_CITATION = {
    "filename": "required_documents_policy.pdf",
    "page": 1,
    "passage": "Valuation report (if required) (fictional – only if required)",
}

# Additional verbatim passages from required_documents_policy.pdf (Page 1)
DOC_SUBMISSION_PROCESS_CITATION = {
    "filename": "required_documents_policy.pdf",
    "page": 1,
    "passage": "Documents submitted via portal or in-branch (fictional process)",
}
DOC_VERIFICATION_TIMELINE_CITATION = {
    "filename": "required_documents_policy.pdf",
    "page": 1,
    "passage": "Verification completed within 5 business days (fictional timeline – not universal)",
}
DOC_MISSING_COMMUNICATION_CITATION = {
    "filename": "required_documents_policy.pdf",
    "page": 1,
    "passage": "Missing documents communicated to customer (fictional process)",
}
DOC_EXPIRY_CITATION = {
    "filename": "required_documents_policy.pdf",
    "page": 1,
    "passage": "Expired documents (older than 6 months) require resubmission (fictional assumption)",
}

HUMAN_DECISION_NOTE = "This is an evidence-based assessment only. Final decisions belong to human employees."


def _cite(passage_citation: Dict[str, Any]) -> Dict[str, Any]:
    """Return a citation containing the exact source filename, page, and passage."""
    return {
        "filename": passage_citation["filename"],
        "page": passage_citation["page"],
        "text": passage_citation["passage"],
    }


def _condition(
    rule: str,
    met: Optional[bool],
    citation: Dict[str, Any],
    reason: str,
    evidence: Optional[List[Dict[str, Any]]] = None,
    condition_type: str = "eligibility",
) -> Dict[str, Any]:
    """Build a consistent condition record. None means unknown, never 0 or False."""
    return {
        "rule": rule,
        "met": met,
        "reason": reason,
        "evidence": evidence if evidence is not None else [_cite(citation)],
        "citation": dict(citation),
        "condition_type": condition_type,
    }


def _as_number(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def _parse_date(value: Any) -> Optional[date]:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None


def _business_days_between(start: date, end: date) -> int:
    """Count weekdays strictly after start and before end; no holiday calendar is assumed."""
    if end <= start:
        return 0
    count = 0
    cursor = date.fromordinal(start.toordinal() + 1)
    while cursor < end:
        if cursor.weekday() < 5:
            count += 1
        cursor = date.fromordinal(cursor.toordinal() + 1)
    return count


def _check_numeric_rule(
    loan_details: Dict[str, Any],
    field: str,
    threshold: float,
    comparator: str,
    rule: str,
    citation: Dict[str, Any],
    display_name: str,
) -> Dict[str, Any]:
    value = _as_number(loan_details.get(field))
    if value is None:
        return _condition(
            rule,
            None,
            citation,
            f"Cannot assess {display_name}: '{field}' is missing or unavailable.",
        )
    passed = value >= threshold if comparator == "min" else value <= threshold
    symbol = ">=" if comparator == "min" else "<="
    reason = (
        f"{display_name} is {value:g}; satisfies policy requirement ({symbol} {threshold:g})."
        if passed
        else f"{display_name} is {value:g}; does not meet policy requirement ({symbol} {threshold:g})."
    )
    return _condition(rule, passed, citation, reason)


def _check_loan_age_rule(
    loan_details: Optional[Dict[str, Any]],
) -> Tuple[Optional[bool], List[Dict[str, Any]], str, Dict[str, Any]]:
    details = loan_details or {}
    result = _check_numeric_rule(
        details, "age_months", 12, "min", "loan_age", LOAN_MOD_AGE_CITATION, "Loan age in months"
    )
    return result["met"], result["evidence"], result["reason"], LOAN_MOD_AGE_CITATION


def _check_on_time_emi_rule(
    loan_details: Optional[Dict[str, Any]],
) -> Tuple[Optional[bool], List[Dict[str, Any]], str, Dict[str, Any]]:
    details = loan_details or {}
    result = _check_numeric_rule(
        details,
        "on_time_emi_count",
        12,
        "min",
        "on_time_emi_count",
        LOAN_MOD_ON_TIME_EMI_CITATION,
        "On-time EMI count",
    )
    return result["met"], result["evidence"], result["reason"], LOAN_MOD_ON_TIME_EMI_CITATION


def _check_dti_rule(
    loan_details: Optional[Dict[str, Any]],
) -> Tuple[Optional[bool], List[Dict[str, Any]], str, Dict[str, Any]]:
    details = loan_details or {}
    result = _check_numeric_rule(
        details,
        "dti_ratio",
        50,
        "max",
        "dti_ratio",
        LOAN_MOD_DTI_CITATION,
        "Debt-to-income ratio (%)",
    )
    return result["met"], result["evidence"], result["reason"], LOAN_MOD_DTI_CITATION


def _check_payment_extension_rule(
    loan_details: Optional[Dict[str, Any]],
) -> Tuple[Optional[bool], List[Dict[str, Any]], str, Dict[str, Any]]:
    details = loan_details or {}
    result = _check_numeric_rule(
        details,
        "payment_extensions_last_12m",
        2,
        "max",
        "payment_extensions",
        LOAN_MOD_PAYMENT_EXT_CITATION,
        "Payment extensions in the last 12 months",
    )
    return result["met"], result["evidence"], result["reason"], LOAN_MOD_PAYMENT_EXT_CITATION


def _check_continuous_payment_history(
    loan_details: Optional[Dict[str, Any]],
) -> Tuple[Optional[bool], List[Dict[str, Any]], str, Dict[str, Any]]:
    details = loan_details or {}
    value = details.get("has_continuous_payment_history")
    if value is True:
        met, reason = (
            True,
            "The supplied loan data marks continuous payment history as present. "
            "The policy does not define this term; employee review is still required.",
        )
    elif value is False:
        met, reason = (
            False,
            "The supplied loan data marks continuous payment history as absent. "
            "The policy does not define this term; employee review is required.",
        )
    else:
        met, reason = (
            None,
            "Continuous payment history cannot be determined. "
            "The policy does not define what 'continuous' means, so no definition has been invented.",
        )
    return met, [_cite(DEFERRAL_CONTINUOUS_CITATION)], reason, DEFERRAL_CONTINUOUS_CITATION


def _check_deferral_max_consecutive(
    loan_details: Optional[Dict[str, Any]],
) -> Tuple[Optional[bool], List[Dict[str, Any]], str, Dict[str, Any]]:
    details = loan_details or {}
    result = _check_numeric_rule(
        details,
        "consecutive_deferred",
        3,
        "max",
        "deferral_max_consecutive",
        DEFERRAL_CONSECUTIVE_CITATION,
        "Consecutive deferred monthly EMIs",
    )
    return result["met"], result["evidence"], result["reason"], DEFERRAL_CONSECUTIVE_CITATION


def _check_deferral_max_total(
    loan_details: Optional[Dict[str, Any]],
) -> Tuple[Optional[bool], List[Dict[str, Any]], str, Dict[str, Any]]:
    details = loan_details or {}
    result = _check_numeric_rule(
        details,
        "total_deferrals",
        2,
        "max",
        "deferral_max_total",
        DEFERRAL_MAX_TOTAL_CITATION,
        "Total deferrals in the loan term",
    )
    return result["met"], result["evidence"], result["reason"], DEFERRAL_MAX_TOTAL_CITATION


def _check_payment_date_change_frequency(
    loan_details: Optional[Dict[str, Any]],
) -> Tuple[Optional[bool], List[Dict[str, Any]], str, Dict[str, Any]]:
    details = loan_details or {}
    result = _check_numeric_rule(
        details,
        "last_payment_date_change_monthsago",
        6,
        "min",
        "payment_date_change_frequency",
        PDC_FREQUENCY_CITATION,
        "Months since the previous payment-date change",
    )
    return result["met"], result["evidence"], result["reason"], PDC_FREQUENCY_CITATION


def _check_new_date_min_gap(
    loan_details: Optional[Dict[str, Any]],
) -> Tuple[Optional[bool], List[Dict[str, Any]], str, Dict[str, Any]]:
    details = loan_details or {}
    original_due = _parse_date(details.get("original_due_date") or details.get("current_due_date"))
    requested_new = _parse_date(details.get("requested_new_date") or details.get("requested_new_due_date"))
    if original_due is None or requested_new is None:
        met = None
        reason = "Cannot assess the 15-day new-date rule: original_due_date and requested_new_date are required."
    else:
        gap = (requested_new - original_due).days
        met = gap >= 15
        reason = (
            f"Requested new date is {gap} calendar days after the original due date; "
            "policy requires at least 15 days."
        )
    return met, [_cite(PDC_NEW_DATE_CITATION)], reason, PDC_NEW_DATE_CITATION


def _check_request_advance(
    loan_details: Optional[Dict[str, Any]],
) -> Tuple[Optional[bool], List[Dict[str, Any]], str, Dict[str, Any]]:
    details = loan_details or {}
    request_date = _parse_date(details.get("request_date") or details.get("request_submission_date"))
    due_date = _parse_date(details.get("original_due_date") or details.get("current_due_date"))
    if request_date is None or due_date is None:
        met = None
        reason = "Cannot assess the 5-business-day request timeline: request_date and original_due_date are required."
    else:
        weekdays = _business_days_between(request_date, due_date)
        met = weekdays >= 5
        reason = (
            f"There are {weekdays} weekdays strictly between request_date and original_due_date. "
            "Weekends are excluded; no holiday calendar was supplied, so public-holiday treatment remains unverified."
        )
    return met, [_cite(PDC_REQUEST_CITATION)], reason, PDC_REQUEST_CITATION


def _check_max_total_changes(
    loan_details: Optional[Dict[str, Any]],
) -> Tuple[Optional[bool], List[Dict[str, Any]], str, Dict[str, Any]]:
    details = loan_details or {}
    result = _check_numeric_rule(
        details,
        "total_payment_date_changes",
        3,
        "max",
        "max_total_date_changes",
        PDC_MAX_CHANGES_CITATION,
        "Payment-date changes in the loan term",
    )
    return result["met"], result["evidence"], result["reason"], PDC_MAX_CHANGES_CITATION


def _check_documentary_evidence(
    loan_details: Optional[Dict[str, Any]],
) -> Tuple[Optional[bool], List[Dict[str, Any]], str, Dict[str, Any]]:
    details = loan_details or {}
    value = details.get("payment_change_evidence")
    if value is True:
        met, reason = True, "The supplied loan data indicates documentary evidence is present."
    elif value is False:
        met, reason = False, "The supplied loan data indicates documentary evidence is absent."
    else:
        met, reason = None, "Documentary evidence status is not available in the supplied loan data."
    return met, [_cite(PCE_DOC_EVIDENCE_CITATION)], reason, PCE_DOC_EVIDENCE_CITATION


def _generate_document_checklist_from_policy(
    customer_id: Optional[str] = None,
    loan_id: Optional[str] = None,
    employment_type: Optional[str] = None,
    is_secured: Optional[bool] = None,
) -> Dict[str, Any]:
    """Return the nine document categories and four process notes from required_documents_policy.pdf.

    When CSV document records exist for `customer_id`, populates actual submitted/verified/
    expired/missing status from `document_submissions.csv` without ever inventing verification.
    """
    document_specs = [
        ("Customer ID proof", "Aadhaar/PAN copy; the policy explicitly calls this a fictional example, not a universal requirement.", DOC_CUSTOMER_ID_CITATION, "conditional_example"),
        ("Address proof", "Utility bill or bank statement.", DOC_ADDRESS_PROOF_CITATION, "listed"),
        ("Latest 3 months salary slips", "Not universally applicable to self-employed customers.", DOC_SALARY_SLIPS_CITATION, "conditional_by_employment_type"),
        ("Form 16 / IT return acknowledgment", "Income document listed in the fictional policy.", DOC_FORM_16_CITATION, "listed"),
        ("Bank statement showing income flow", "Income-flow document listed in the fictional policy.", DOC_BANK_STATEMENT_CITATION, "listed"),
        ("Current loan statement", "Loan document listed in the fictional policy.", DOC_LOAN_STATEMENT_CITATION, "listed"),
        ("EMI payment history", "Payment-history document listed in the fictional policy.", DOC_EMI_HISTORY_CITATION, "listed"),
        ("Property documents", "Only if the loan is secured.", DOC_PROPERTY_DOCS_CITATION, "conditional_if_secured"),
        ("Valuation report", "Only if a valuation report is required.", DOC_VALUATION_REPORT_CITATION, "conditional_if_required"),
    ]

    verification_result = None
    if isinstance(customer_id, str) and customer_id.strip():
        verification_result = document_tool.verify_submission(
            customer_id.strip(),
            [spec[0] for spec in document_specs],
            loan_id=loan_id,
        )
    records_available = bool(verification_result and verification_result.get("records_available"))
    category_status = (verification_result or {}).get("category_status", {})

    required_docs = []
    for category, description, citation, applicability in document_specs:
        note_desc = description
        if category == "Latest 3 months salary slips" and employment_type == "self_employed":
            note_desc += " Customer employment_type is self_employed (conditional)."
        elif category == "Property documents" and is_secured is False:
            note_desc += " Loan is unsecured (conditional)."

        if records_available and category in category_status:
            cat_info = category_status[category]
            required_docs.append({
                "category": category,
                "description": note_desc,
                "applicability": applicability,
                "submitted": cat_info["submitted"],
                "verified": cat_info["verified"],
                "status": cat_info["status"],
                "document_id": cat_info.get("document_id"),
                "submission_date": cat_info.get("submission_date"),
                "expiry_date": cat_info.get("expiry_date"),
                "citation": _cite(citation),
                "reason": cat_info["reason"],
            })
        else:
            required_docs.append({
                "category": category,
                "description": note_desc,
                "applicability": applicability,
                "submitted": None,
                "verified": None,
                "status": "not_checked",
                "citation": _cite(citation),
                "reason": "Submission and verification status are unknown because no actual document-submission records were supplied.",
            })

    expired_count = len((verification_result or {}).get("expired", []))
    expiry_note = (
        f"{expired_count} expired document(s) detected in CSV (>6 months old); resubmission required."
        if records_available and expired_count > 0
        else (
            "No expired documents detected in supplied CSV submissions."
            if records_available
            else "The policy states documents older than six months require resubmission; actual document dates were not supplied."
        )
    )
    process_specs = [
        ("Submission channel", DOC_SUBMISSION_PROCESS_CITATION, "The policy describes portal or in-branch submission; this does not prove a submission occurred."),
        ("Verification timeline", DOC_VERIFICATION_TIMELINE_CITATION, "The five-business-day timeline is a fictional process note, not proof that verification occurred."),
        ("Missing-document communication", DOC_MISSING_COMMUNICATION_CITATION, "The policy describes communication of missing documents; no communication record was supplied."),
        ("Expired-document resubmission", DOC_EXPIRY_CITATION, expiry_note),
    ]

    if records_available and verification_result is not None:
        explanation = (
            "The checklist separates nine document categories from four process/timeline passages in "
            "required_documents_policy.pdf (Page 1) and cross-checks actual CSV records: "
            f"{verification_result['message']} "
            + HUMAN_DECISION_NOTE
        )
        submitted_docs = verification_result.get("submitted", [])
        missing_docs = verification_result.get("missing", [])
    else:
        explanation = (
            "The checklist separates nine document categories from four process/timeline passages in "
            "required_documents_policy.pdf (Page 1). These are fictional demonstration-policy statements. "
            "No submission or verification status is asserted because no document records were supplied. "
            + HUMAN_DECISION_NOTE
        )
        submitted_docs = []
        missing_docs = []

    return {
        "required_docs": required_docs,
        "submitted_docs": submitted_docs,
        "missing_docs": missing_docs,
        "verified_docs": (verification_result or {}).get("verified", []),
        "pending_docs": (verification_result or {}).get("pending", []),
        "rejected_docs": (verification_result or {}).get("rejected", []),
        "expired_docs": (verification_result or {}).get("expired", []),
        "records_available": records_available,
        "process_requirements": [
            {
                "requirement": name,
                "citation": _cite(citation),
                "note": note,
                "status": "checked" if (records_available and name == "Expired-document resubmission") else "not_verified",
            }
            for name, citation, note in process_specs
        ],
        "explanation": explanation,
    }


def _extract_policy_findings(policy_evidence: Any) -> Tuple[List[Dict[str, Any]], bool]:
    if not isinstance(policy_evidence, dict):
        return [], False
    if bool(policy_evidence.get("no_evidence")) or bool(policy_evidence.get("escalation_required")):
        return [], False
    raw = policy_evidence.get("passages")
    if raw is None:
        raw = policy_evidence.get("results")
    if not isinstance(raw, list):
        raw = []
    findings: List[Dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        finding = dict(item)
        if "text" not in finding and isinstance(finding.get("page_content"), str):
            finding["text"] = finding["page_content"]
        if finding.get("filename") and finding.get("page"):
            findings.append(finding)
    return findings, bool(findings)


def _build_result(
    status: str,
    met_conditions: List[Dict[str, Any]],
    unmet_conditions: List[Dict[str, Any]],
    unknown_conditions: List[Dict[str, Any]],
    policy_findings: List[Dict[str, Any]],
    missing_information: List[str],
    explanation: str,
    informational_findings: Optional[List[Dict[str, Any]]] = None,
    checklist: Optional[Dict[str, Any]] = None,
    escalation_required: bool = False,
) -> Dict[str, Any]:
    return {
        "eligibility_status": status,
        "met_conditions": met_conditions,
        "unmet_conditions": unmet_conditions,
        "unknown_conditions": unknown_conditions,
        "informational_findings": informational_findings or [],
        "policy_findings": policy_findings,
        "document_checklist": checklist if checklist is not None else _generate_document_checklist_from_policy(),
        "missing_information": missing_information,
        "escalation_required": escalation_required,
        "explanation": explanation,
    }


def assess_eligibility(
    request_type: str,
    customer_id: str,
    loan_id: Optional[str] = None,
    supplied_loan_data: Optional[Dict[str, Any]] = None,
    request_context: Optional[Dict[str, Any]] = None,
    supplied_policy_evidence: Optional[Dict[str, Any]] = None,
    supplied_investigation: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Assess eligibility using retrieved account data and cited fictional policy rules.

    Produces evidence-backed findings only; never approves or rejects requests.
    Missing values remain unknown (None), never silently converted to 0 or False.
    When called by LangGraph, accepts ``supplied_policy_evidence`` and
    ``supplied_investigation`` to avoid duplicate RAG and CSV lookups.
    """
    if request_type not in VALID_REQUEST_TYPES:
        return _build_result(
            "cannot_determine",
            [],
            [],
            [],
            [],
            [f"Invalid request type: {request_type}"],
            f"Invalid request type. Expected one of: {', '.join(VALID_REQUEST_TYPES)}. {HUMAN_DECISION_NOTE}",
            escalation_required=False,
        )
    if not isinstance(customer_id, str) or not customer_id.strip():
        return _build_result(
            "cannot_determine",
            [],
            [],
            [],
            [],
            ["customer_id is required"],
            f"A customer identifier is required before investigation. {HUMAN_DECISION_NOTE}",
            escalation_required=False,
        )

    missing: List[str] = []
    query_map = {
        "payment_change": "Why did my loan payment EMI change? payment change explanation documentary evidence",
        "payment_deferral": "Can I defer my next monthly EMI payment? deferral conditions",
        "payment_date_change": "Can I change my payment due date? payment date change conditions",
        "loan_modification": "Am I eligible for a loan modification? loan modification eligibility",
        "documents_needed": "What documents do I need to submit? document categories",
    }
    if supplied_policy_evidence is not None:
        policy_evidence = supplied_policy_evidence
    else:
        try:
            policy_evidence = policy_retrieve_policy(
                query=query_map[request_type],
                request_type=request_type,
            )
        except Exception as exc:
            policy_evidence = {"passages": [], "no_evidence": True, "escalation_required": True}
            missing.append(f"Policy retrieval failed: {type(exc).__name__}")

    policy_findings, policy_available = _extract_policy_findings(policy_evidence)
    if not policy_available:
        missing.append("Relevant policy evidence was not returned by policy retrieval; escalate for policy review.")

    if isinstance(supplied_investigation, dict):
        investigation = supplied_investigation
    else:
        try:
            if supplied_loan_data is not None:
                investigation = investigate_request(
                    request_type=request_type,
                    customer_id=customer_id,
                    loan_id=loan_id,
                    supplied_loan_data=supplied_loan_data,
                )
            else:
                investigation = investigate_request(
                    request_type=request_type,
                    customer_id=customer_id,
                    loan_id=loan_id,
                )
        except Exception as exc:
            investigation = {}
            missing.append(f"Account investigation failed: {type(exc).__name__}")

    if not isinstance(investigation, dict):
        investigation = {}
        missing.append("Account investigator returned no structured result.")

    customer_profile = investigation.get("customer_profile") if isinstance(investigation.get("customer_profile"), dict) else {}
    raw_loan_details = investigation.get("loan_details")
    loan_details_dict = dict(raw_loan_details) if isinstance(raw_loan_details, dict) else {}
    effective_loan_id = investigation.get("loan_id") or loan_id

    checklist = _generate_document_checklist_from_policy(
        customer_id=customer_id if supplied_loan_data is None else None,
        loan_id=effective_loan_id,
        employment_type=customer_profile.get("employment_type"),
        is_secured=loan_details_dict.get("is_secured"),
    )
    if request_type == "documents_needed":
        if checklist.get("missing_docs"):
            missing.append("missing_documents: " + ", ".join(checklist["missing_docs"]))
        if checklist.get("expired_docs"):
            missing.append("expired_documents_resubmission: " + ", ".join(checklist["expired_docs"]))
        explanation = (
            checklist["explanation"]
            if policy_available
            else f"Policy retrieval did not return verifiable passages; escalate for manual policy review. {checklist['explanation']}"
        )
        return _build_result(
            "cannot_determine",
            [],
            [],
            [],
            policy_findings,
            list(dict.fromkeys(missing)),
            explanation,
            checklist=checklist,
            escalation_required=not policy_available,
        )

    if not isinstance(raw_loan_details, dict):
        loan_details = {}
        missing.append("loan_details were not returned by the account investigator.")
    else:
        loan_details = dict(raw_loan_details)
    if isinstance(request_context, dict) and loan_details:
        for req_key in ("requested_new_date", "request_date"):
            if loan_details.get(req_key) is None and request_context.get(req_key) is not None:
                loan_details[req_key] = request_context[req_key]
    investigator_missing = investigation.get("missing_information", [])
    if isinstance(investigator_missing, list):
        missing.extend(str(item) for item in investigator_missing if item)

    conditions: List[Dict[str, Any]] = []
    informational: List[Dict[str, Any]] = []

    def add_check(rule: str, result: Tuple[Optional[bool], List[Dict[str, Any]], str, Dict[str, Any]]) -> None:
        met, evidence, reason, citation = result
        conditions.append(_condition(rule, met, citation, reason, evidence))

    if request_type == "loan_modification":
        add_check("loan_age", _check_loan_age_rule(loan_details))
        add_check("on_time_emi_count", _check_on_time_emi_rule(loan_details))
        add_check("dti_ratio", _check_dti_rule(loan_details))
        add_check("payment_extensions", _check_payment_extension_rule(loan_details))

    elif request_type == "payment_deferral":
        add_check("continuous_payment_history", _check_continuous_payment_history(loan_details))
        add_check("deferral_max_consecutive", _check_deferral_max_consecutive(loan_details))
        add_check("deferral_max_total", _check_deferral_max_total(loan_details))
        informational.append(_condition(
            "deferred_emi_treatment",
            None,
            DEFERRAL_EMI_TREATMENT_CITATION,
            "Disclosure only: the fictional policy says deferred EMIs are added to principal at term end.",
            condition_type="informational",
        ))
        informational.append(_condition(
            "interest_accrual_on_deferred_amounts",
            None,
            DEFERRAL_INTEREST_CITATION,
            "Disclosure only: the fictional policy says interest continues to accrue on deferred amounts.",
            condition_type="informational",
        ))

    elif request_type == "payment_date_change":
        add_check("payment_date_change_frequency", _check_payment_date_change_frequency(loan_details))
        add_check("new_date_minimum_15_day_gap", _check_new_date_min_gap(loan_details))
        add_check("max_total_date_changes", _check_max_total_changes(loan_details))
        request_timing = _check_request_advance(loan_details)
        timing_cond = _condition(
            "request_at_least_5_business_days_before_due_date",
            request_timing[0],
            PDC_REQUEST_CITATION,
            request_timing[2],
            request_timing[1],
            condition_type="process",
        )
        timing_cond["note"] = (
            "Process/timing requirement; shown separately and not used as an eligibility gate. "
            "Weekends are excluded; holiday calendar unavailable."
        )
        informational.append(timing_cond)

    elif request_type == "payment_change":
        add_check("documentary_evidence_for_change_reason", _check_documentary_evidence(loan_details))
        informational.append(_condition(
            "customer_advance_notification",
            None,
            PCE_ADVANCE_NOTICE_CITATION,
            "Notification/process requirement: customer must be informed at least 15 days in advance. No notification record was supplied.",
            condition_type="process",
        ))
        informational.append(_condition(
            "banking_regulatory_compliance",
            None,
            PCE_BANKING_COMPLIANCE_CITATION,
            "The cited fictional passage does not identify actual regulations. No regulatory compliance checks are inferred or implemented.",
            condition_type="informational",
        ))
        informational.append(_condition(
            "calculation_derivation_disclosure",
            None,
            PCE_CALC_DERIVATION_CITATION,
            "The policy calls for showing how a new EMI is derived. Deterministic calculation results must come from the payment-calculation tool.",
            condition_type="informational",
        ))
        informational.append(_condition(
            "policy_reference_disclosure",
            None,
            PCE_POLICY_REF_CITATION,
            "Policy references accompany each condition; citations are included with the findings.",
            condition_type="informational",
        ))

    # Explicit met / unmet / unknown buckets
    met_conditions = [item for item in conditions if item["met"] is True]
    unmet_conditions = [item for item in conditions if item["met"] is False]
    unknown_conditions = [item for item in conditions if item["met"] is None]
    for item in unknown_conditions:
        missing.append(f"{item['rule']}: {item['reason']}")

    any_false = bool(unmet_conditions)
    any_unknown = bool(unknown_conditions)
    escalation_required = not policy_available

    if not policy_available:
        status = "cannot_determine"
        explanation = (
            "Eligibility cannot be determined because policy retrieval did not provide verifiable passages; "
            "escalate to human employee for manual policy review."
        )
        if any_false:
            explanation += (
                " Some data checks appear not to meet the fictional policy rules, "
                "but missing policy evidence prevents a complete assessment."
            )
    elif any_false:
        status = "ineligible"
        reasons = [item["reason"] for item in unmet_conditions if item.get("reason")]
        explanation = "One or more policy-stated conditions are not met: " + "; ".join(reasons)
    elif any_unknown or not conditions:
        status = "cannot_determine"
        unknown_rules = [item["rule"] for item in unknown_conditions]
        explanation = "Eligibility cannot be determined because required evidence or data is missing."
        if unknown_rules:
            explanation += " Unknown conditions: " + ", ".join(unknown_rules) + "."
    else:
        status = "eligible"
        explanation = "All assessed policy-stated eligibility conditions are met based on the supplied data."

    if missing:
        explanation += " Missing/integration information: " + "; ".join(dict.fromkeys(missing)) + "."
    explanation += " " + HUMAN_DECISION_NOTE

    return _build_result(
        status,
        met_conditions,
        unmet_conditions,
        unknown_conditions,
        policy_findings,
        list(dict.fromkeys(missing)),
        explanation,
        informational_findings=informational,
        checklist=checklist,
        escalation_required=escalation_required,
    )


# ---------------------------------------------------------------------------
# Test harness — synthetic fixtures only, calling real Eligibility & Policy Agents
# ---------------------------------------------------------------------------

def _quick_tests() -> None:
    """Phase 3 sanity checks for the Eligibility and Document Agent."""
    from unittest.mock import patch

    # 1. loan_modification eligible (controlled synthetic fixture + live RAG policy)
    res_mod_ok = assess_eligibility(
        "loan_modification",
        "SYNTH-CUST-001",
        "SYNTH-LOAN-001",
        supplied_loan_data={
            "age_months": 18,
            "on_time_emi_count": 15,
            "dti_ratio": 45.0,
            "payment_extensions_last_12m": 1,
        },
    )
    assert res_mod_ok["eligibility_status"] == "eligible", res_mod_ok
    assert len(res_mod_ok["met_conditions"]) == 4
    assert res_mod_ok["unmet_conditions"] == []
    assert res_mod_ok["unknown_conditions"] == []
    assert res_mod_ok["escalation_required"] is False
    assert len(res_mod_ok["policy_findings"]) > 0
    assert res_mod_ok["policy_findings"][0]["filename"] == "loan_modification_policy.pdf"
    assert res_mod_ok["explanation"].endswith(HUMAN_DECISION_NOTE)
    print("PASS: Test 1 loan_modification eligible with exact PDF citations")

    # 2. loan_modification ineligible due to DTI > 50%
    res_mod_dti = assess_eligibility(
        "loan_modification",
        "SYNTH-CUST-002",
        "SYNTH-LOAN-002",
        supplied_loan_data={
            "age_months": 18,
            "on_time_emi_count": 15,
            "dti_ratio": 55.0,
            "payment_extensions_last_12m": 1,
        },
    )
    assert res_mod_dti["eligibility_status"] == "ineligible", res_mod_dti
    assert len(res_mod_dti["unmet_conditions"]) == 1
    assert res_mod_dti["unmet_conditions"][0]["rule"] == "dti_ratio"
    print("PASS: Test 2 loan_modification ineligible on DTI > 50%")

    # 3. Missing data (pending CSV) -> cannot_determine, unknown_conditions populated, NOT defaulted to 0/False
    res_missing = assess_eligibility("loan_modification", "CUST-003")
    assert res_missing["eligibility_status"] == "cannot_determine", res_missing
    assert res_missing["met_conditions"] == []
    assert res_missing["unmet_conditions"] == []
    assert len(res_missing["unknown_conditions"]) == 4
    assert all(c["met"] is None for c in res_missing["unknown_conditions"])
    print("PASS: Test 3 missing loan_details -> cannot_determine with explicit unknown_conditions")

    # 4. payment_deferral: missing continuous_payment_history -> cannot_determine (no invented definition)
    res_def_gap = assess_eligibility(
        "payment_deferral",
        "SYNTH-CUST-004",
        "SYNTH-LOAN-004",
        supplied_loan_data={"consecutive_deferred": 1, "total_deferrals": 1},
    )
    assert res_def_gap["eligibility_status"] == "cannot_determine", res_def_gap
    assert any(c["rule"] == "continuous_payment_history" and c["met"] is None for c in res_def_gap["unknown_conditions"])
    assert len(res_def_gap["informational_findings"]) == 2
    print("PASS: Test 4 payment_deferral preserves continuous_payment_history gap as unknown")

    # 5. payment_date_change: 15-day gap treated as substantive condition (10 days -> ineligible)
    res_pdc_fail = assess_eligibility(
        "payment_date_change",
        "SYNTH-CUST-005",
        "SYNTH-LOAN-005",
        supplied_loan_data={
            "last_payment_date_change_monthsago": 12,
            "original_due_date": "2026-06-10",
            "requested_new_date": "2026-06-20",
            "request_date": "2026-06-01",
            "total_payment_date_changes": 1,
        },
    )
    assert res_pdc_fail["eligibility_status"] == "ineligible", res_pdc_fail
    assert any(c["rule"] == "new_date_minimum_15_day_gap" and c["met"] is False for c in res_pdc_fail["unmet_conditions"])
    assert any(c["condition_type"] == "process" for c in res_pdc_fail["informational_findings"])
    print("PASS: Test 5 payment_date_change 15-day gap enforced as substantive condition")

    # 6. payment_change: missing documentary evidence -> cannot_determine, process notes separate
    res_pc_missing = assess_eligibility(
        "payment_change",
        "SYNTH-CUST-006",
        "SYNTH-LOAN-006",
        supplied_loan_data={"principal": 100000, "annual_rate": 10, "term_months": 12},
    )
    assert res_pc_missing["eligibility_status"] == "cannot_determine", res_pc_missing
    assert any(c["rule"] == "documentary_evidence_for_change_reason" for c in res_pc_missing["unknown_conditions"])
    assert len(res_pc_missing["informational_findings"]) == 4
    print("PASS: Test 6 payment_change missing documentary evidence -> cannot_determine")

    # 7. documents_needed without CSV records: 9 required docs, submitted/verified=None (never claimed verified)
    res_docs = assess_eligibility("documents_needed", "SYNTH-CUST-007")
    checklist = res_docs["document_checklist"]
    assert res_docs["eligibility_status"] == "cannot_determine"
    assert len(checklist["required_docs"]) == 9
    assert all(d["submitted"] is None and d["verified"] is None for d in checklist["required_docs"])
    assert len(checklist["process_requirements"]) == 4
    print("PASS: Test 7 documents_needed checklist separates 9 categories & 4 process notes")

    # 7b. documents_needed with real CSV customer verifies submitted/verified/missing docs
    res_csv_docs = assess_eligibility("documents_needed", "CUST-001", "LOAN-001")
    csv_checklist = res_csv_docs["document_checklist"]
    assert csv_checklist["records_available"] is True
    assert len(csv_checklist["verified_docs"]) > 0
    print("PASS: Test 7b documents_needed integrates real CSV document submissions")

    # 8. Missing policy evidence -> cannot_determine and escalation_required=True
    with patch.object(sys.modules[__name__], "policy_retrieve_policy") as mock_pol:
        mock_pol.return_value = {"passages": [], "no_evidence": True, "escalation_required": True}
        res_no_pol = assess_eligibility(
            "loan_modification",
            "SYNTH-CUST-008",
            "SYNTH-LOAN-008",
            supplied_loan_data={
                "age_months": 18,
                "on_time_emi_count": 15,
                "dti_ratio": 40.0,
                "payment_extensions_last_12m": 0,
            },
        )
    assert res_no_pol["eligibility_status"] == "cannot_determine"
    assert res_no_pol["escalation_required"] is True
    assert "escalate" in res_no_pol["explanation"].lower()
    print("PASS: Test 8 missing policy evidence -> cannot_determine and escalation_required=True")

    # 9. Invalid request_type & empty customer_id
    res_bad_rt = assess_eligibility("invalid_type", "CUST-009")
    assert res_bad_rt["eligibility_status"] == "cannot_determine"
    res_bad_cust = assess_eligibility("loan_modification", "   ")
    assert res_bad_cust["eligibility_status"] == "cannot_determine"
    print("PASS: Test 9 invalid inputs handled cleanly")

    print("\nAll Eligibility & Document Agent _quick_tests passed!")


if __name__ == "__main__":
    _quick_tests()