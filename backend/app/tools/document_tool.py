from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Document status check
# ---------------------------------------------------------------------------

def check_document_status(document_id: str) -> dict:
    """Check the verification status of a document.

    Placeholder until Member 2's CSV document structure is available.
    Return status fields that the frontend can display.
    """
    return {
        "document_id": document_id,
        "status": "pending",
        "received_date": None,
        "verified": False,
        "message": "Document status check requires Member 2's CSV document data. "
        "Coordinate with Member 2 before implementing.",
    }


# ---------------------------------------------------------------------------
# Document checklist generation
# ---------------------------------------------------------------------------

def generate_document_checklist(request_type: str) -> list:
    """Generate a list of required documents for a given request type.

    Placeholder until Member 2 provides the CSV schema mapping request types
    to required document types. Do not invent document names or requirements.

    Returns a list of doc items that the frontend can display.
    """
    return [
        {
            "doc_id": "pending",
            "doc_name": "Document checklist under development",
            "required": True,
            "message": "Document checklist requires Member 2's CSV schema. "
            "Coordinate with Member 2 before implementing.",
        }
    ]


# ---------------------------------------------------------------------------
# Document submission verification
# ---------------------------------------------------------------------------

def verify_submission(customer_id: str, required_docs: list) -> dict:
    """Verify which documents have been submitted by a customer.

    Placeholder until Member 2 provides customer document data from the CSV.
    Return structured info the frontend can display.
    """
    return {
        "customer_id": customer_id,
        "submitted": [],
        "pending": [],
        "missing": required_docs if required_docs else [],
        "message": "Document submission verification requires Member 2's CSV customer data. "
        "Coordinate with Member 2 before implementing.",
    }
