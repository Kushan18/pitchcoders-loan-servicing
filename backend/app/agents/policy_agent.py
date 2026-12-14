from __future__ import annotations

from typing import Any, Dict, List, Optional

from backend.app.rag import vector_store


# ---------------------------------------------------------------------------
# Policy Agent – retrieves policy passages using RAG
# ---------------------------------------------------------------------------

VALID_REQUEST_TYPES = [
    "payment_change",
    "payment_deferral",
    "payment_date_change",
    "loan_modification",
    "documents_needed",
]

REQUEST_TYPE_TO_PDF = {
    "payment_change": "payment_change_explanations.pdf",
    "payment_deferral": "deferral_policy.pdf",
    "payment_date_change": "payment_date_change_policy.pdf",
    "loan_modification": "loan_modification_policy.pdf",
    "documents_needed": "required_documents_policy.pdf",
}

NO_EVIDENCE_THRESHOLD = getattr(vector_store, "NO_EVIDENCE_DISTANCE_THRESHOLD", 0.75)


def _validate_request_type(request_type: Optional[str]) -> None:
    if request_type is not None and request_type not in VALID_REQUEST_TYPES:
        raise ValueError(
            f"Invalid request_type '{request_type}'. Must be one of: {VALID_REQUEST_TYPES}"
        )


# ---------------------------------------------------------------------------
# 1. Policy Search (searches all policies via vector_store, then prioritizes)
# ---------------------------------------------------------------------------

def search_policies(
    query: str,
    request_type: Optional[str] = None,
    n_results: int = 4,
) -> Dict[str, Any]:
    """Search for relevant policy passages using vector_store.search_policies().

    Prioritizes passages from the primary PDF for *request_type* when available,
    never invents passages, and withholds irrelevant hits when no_evidence=True.
    """
    _validate_request_type(request_type)

    if not isinstance(query, str) or not query.strip():
        return {
            "results": [],
            "no_evidence": True,
            "query": query,
        }

    search_result = vector_store.search_policies(
        query=query,
        n_results=max(10, n_results),
    )

    raw_results = search_result.get("results", [])
    no_evidence = bool(search_result.get("no_evidence", True)) or not raw_results

    if no_evidence:
        return {
            "results": [],
            "no_evidence": True,
            "query": query,
        }

    # Filter out irrelevant tail results beyond the relevance threshold
    relevant_results = [
        r for r in raw_results
        if float(r.get("distance", 1.0)) <= NO_EVIDENCE_THRESHOLD
    ]
    if not relevant_results:
        return {
            "results": [],
            "no_evidence": True,
            "query": query,
        }

    if request_type:
        target_pdf = REQUEST_TYPE_TO_PDF.get(request_type, "")
        relevant_results = sorted(
            relevant_results,
            key=lambda r: (0 if r.get("filename") == target_pdf else 1, float(r.get("distance", 1.0))),
        )

    return {
        "results": relevant_results[:n_results],
        "no_evidence": False,
        "query": query,
    }


# ---------------------------------------------------------------------------
# 2. Structured Policy Findings
# ---------------------------------------------------------------------------

def search_and_explain(
    query: str,
    request_type: Optional[str] = None,
) -> Dict[str, Any]:
    """Search for relevant policy passages and return structured, cited findings."""
    search_result = search_policies(
        query=query,
        request_type=request_type,
        n_results=4,
    )

    results = search_result.get("results", [])
    no_evidence = bool(search_result.get("no_evidence", True)) or not results

    if no_evidence:
        limitations = (
            "No relevant policy passages found in the knowledge base. "
            "Escalate to human employee for manual policy review."
        )
        return {
            "passages": [],
            "references": [],
            "explanation": limitations,
            "no_evidence": True,
            "escalation_required": True,
            "limitations": limitations,
        }

    passages: List[Dict[str, Any]] = []
    references: List[Dict[str, Any]] = []

    for r in results:
        metadata = r.get("metadata", {}) or {}
        filename = r.get("filename", "unknown")
        page = r.get("page", 0)
        distance = float(r.get("distance", 1.0))
        text = r.get("text", "")

        passages.append({
            "text": text,
            "filename": filename,
            "page": page,
            "distance": distance,
        })
        references.append({
            "policy_type": filename,
            "filename": filename,
            "page": page,
            "section_id": metadata.get("chunk_index", 0),
            "document_name": filename,
            "distance": distance,
        })

    explanation = (
        f"Found {len(passages)} relevant policy passage(s) from the knowledge base. "
        "Each passage is cited with its source document, page number, and retrieval distance:\n"
    )
    for i, p in enumerate(passages, 1):
        snippet = p["text"].replace("\n", " ")[:150]
        explanation += f"{i}. {p['filename']} (page {p['page']}, distance={p['distance']:.4f}): {snippet}...\n"

    return {
        "passages": passages,
        "references": references,
        "explanation": explanation,
        "no_evidence": False,
        "escalation_required": False,
        "limitations": "",
    }


# ---------------------------------------------------------------------------
# 3. Policy Agent Entry Point
# ---------------------------------------------------------------------------

def retrieve_policy(
    query: str,
    request_type: Optional[str] = None,
) -> Dict[str, Any]:
    """Main entry point for the Policy Agent."""
    return search_and_explain(query=query, request_type=request_type)


# ---------------------------------------------------------------------------
# Test Harness
# ---------------------------------------------------------------------------

def _quick_tests() -> None:
    """Phase 3 sanity checks for the Policy Agent."""

    expected_pdfs = {
        "payment_change": ("payment_change_explanations.pdf", "Why did my loan payment EMI change?"),
        "payment_deferral": ("deferral_policy.pdf", "Can I defer my next monthly EMI payment?"),
        "payment_date_change": ("payment_date_change_policy.pdf", "Can I change my payment due date?"),
        "loan_modification": ("loan_modification_policy.pdf", "Am I eligible for a loan modification?"),
        "documents_needed": ("required_documents_policy.pdf", "What documents do I need to submit?"),
    }

    # 1. All 5 official request types return exact filename, page, text, distance
    for rt, (expected_pdf, query) in expected_pdfs.items():
        res = retrieve_policy(query=query, request_type=rt)
        assert res["no_evidence"] is False, f"{rt} returned no_evidence=True"
        assert res["escalation_required"] is False
        assert len(res["passages"]) > 0
        top = res["passages"][0]
        assert top["filename"] == expected_pdf, f"{rt}: expected {expected_pdf}, got {top['filename']}"
        assert top["page"] == 1
        assert isinstance(top["distance"], float) and top["distance"] <= NO_EVIDENCE_THRESHOLD
        assert len(top["text"]) > 0
        ref0 = res["references"][0]
        assert ref0["filename"] == expected_pdf and ref0["page"] == 1
    print("PASS: All 5 request types retrieve exact policy filename, page, passage, and distance")

    # 2. Search without request_type filter
    res_unfiltered = search_policies("deferral conditions")
    assert res_unfiltered["no_evidence"] is False
    assert res_unfiltered["results"][0]["filename"] == "deferral_policy.pdf"
    print("PASS: Unfiltered search_policies works accurately")

    # 3. Unrelated / empty queries trigger no_evidence=True & escalation_required=True
    for bad_q in ["quantum computing policy", "How do I bake a chocolate cake?", "   "]:
        res_none = retrieve_policy(bad_q)
        assert res_none["no_evidence"] is True, f"Expected no_evidence=True for {bad_q!r}"
        assert res_none["escalation_required"] is True
        assert res_none["passages"] == []
        assert res_none["references"] == []
        assert "Escalate" in res_none["explanation"]
    print("PASS: Unrelated and empty queries trigger no_evidence=True and escalation_required=True")

    # 4. Invalid request_type rejected
    try:
        retrieve_policy("deferral conditions", request_type="invalid_type")
        raise AssertionError("Expected ValueError for invalid request_type")
    except ValueError:
        print("PASS: Invalid request_type rejected")

    print("\nAll Policy Agent _quick_tests passed!")


if __name__ == "__main__":
    _quick_tests()
