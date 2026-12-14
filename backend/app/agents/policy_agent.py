from __future__ import annotations

from typing import Any, Dict, List, Optional

from backend.app.rag import vector_store


# ---------------------------------------------------------------------------
# Policy Agent – retrieves policy passages using RAG
# ---------------------------------------------------------------------------

# Valid request types (matching the five official customer request types)
VALID_REQUEST_TYPES = [
    "payment_change",
    "payment_deferral",
    "payment_date_change",
    "loan_modification",
    "documents_needed",
]


# Map request types to their primary policy PDF
REQUEST_TYPE_TO_PDF = {
    "payment_change": "payment_change_explanations.pdf",
    "payment_deferral": "deferral_policy.pdf",
    "payment_date_change": "payment_date_change_policy.pdf",
    "loan_modification": "loan_modification_policy.pdf",
    "documents_needed": "required_documents_policy.pdf",
}


# ---------------------------------------------------------------------------
# 1. Policy Search (always searches all policies, then filters/prioritizes)
# ---------------------------------------------------------------------------

def search_policies(
    query: str,
    request_type: Optional[str] = None,
    n_results: int = 4,
) -> Dict[str, Any]:
    """Search for relevant policy passages.

    Searches all policy documents and returns the most relevant results.
    If request_type is provided, prioritizes results from the relevant PDF
    but does not exclude other relevant passages.

    Parameters:
    - query: Natural language search query
    - request_type: Optional request type to prioritize relevant policies
    - n_results: Number of top results to return

    Returns:
    - Dict with keys: results, no_evidence, query
    """
    # Always search all policies first
    search_result = vector_store.search_policies(
        query=query,
        n_results=10,  # Get more results to allow filtering
    )

    results = search_result.get("results", [])
    no_evidence = search_result.get("no_evidence", True)

    # If request_type provided, prioritize results from relevant PDF
    if request_type:
        target_pdf = REQUEST_TYPE_TO_PDF.get(request_type, "")
        # Sort: relevant PDF first, then by distance
        sorted_results = sorted(
            results,
            key=lambda r: (0 if r.get("filename") == REQUEST_TYPE_TO_PDF.get(request_type, "") else 1, r.get("distance", 1.0))
        )
        results = sorted_results[:4]

    return {
        "results": results[:n_results],
        "no_evidence": search_result.get("no_evidence", True),
        "query": query,
    }


# ---------------------------------------------------------------------------
# 2. Structured Policy Findings
# ---------------------------------------------------------------------------

def search_and_explain(
    query: str,
    request_type: Optional[str] = None,
) -> Dict[str, Any]:
    """Search for relevant policy passages and return structured findings.

    Every finding includes source filename, page number, and distance.
    No policy content is invented. Results are returned regardless of the
    no_evidence flag, but relevance is clearly indicated.

    Parameters:
    - query: Natural language search query
    - request_type: Optional request type to prioritize relevant policies

    Returns:
    - Dict with:
        - passages: List of dicts with text, filename, page, distance
        - references: List of dicts with policy_type, section_id, document_name
        - explanation: Concise summary citing the passages
        - no_evidence: bool indicating if relevant evidence was found
        - limitations: String describing limitations or gaps
    """
    # Search for relevant passages (search all, then prioritize)
    search_result = search_policies(
        query=query,
        request_type=request_type,
        n_results=4,
    )

    results = search_result.get("results", [])
    no_evidence = search_result.get("no_evidence", True)

    passages = []
    references = []

    for result in results:
        metadata = result.get("metadata", {})
        passages.append({
            "text": result.get("text", ""),
            "filename": result.get("filename", "unknown"),
            "page": result.get("page", 0),
            "distance": result.get("distance", 1.0),
        })

        references.append({
            "policy_type": result.get("filename", "unknown"),
            "section_id": metadata.get("chunk_index", 0),
            "document_name": result.get("filename", "unknown"),
            "distance": result.get("distance", 1.0),
        })

    # Build explanation
    if results:
        explanation = f"Found {len(results)} relevant policy passage(s) from the knowledge base. "
        explanation += "Each passage is cited with its source document and page reference. "
        explanation += "The following passages were retrieved:\n"
        for i, r in enumerate(results, 1):
            explanation += f"{i}. {r['filename']} (page {r['page']}, distance={r['distance']:.3f}): {r['text'][:150]}...\n"
    else:
        explanation = "No relevant policy passages found in the knowledge base."

    # Limitations
    if not results:
        limitations = "No relevant policy passages found in the knowledge base. Escalate to employee for manual policy review."
    elif no_evidence:
        limitations = (
            f"Retrieved passages have cosine distance > 0.75 (current best: {min(r.get('distance', 1.0) for r in results):.3f}). "
            "Results may not be directly relevant to the query. Manual verification of relevance recommended."
        )
    else:
        limitations = ""

    return {
        "passages": [
            {
                "text": r.get("text", ""),
                "filename": r.get("filename", "unknown"),
                "page": r.get("page", 0),
                "distance": r.get("distance", 1.0),
            }
            for r in results
        ],
        "references": [
            {
                "policy_type": r.get("filename", "unknown"),
                "section_id": r.get("metadata", {}).get("chunk_index", 0),
                "document_name": r.get("filename", "unknown"),
                "distance": r.get("distance", 1.0),
            }
            for r in results
        ],
        "explanation": explanation,
        "no_evidence": no_evidence,
        "limitations": limitations,
    }


# ---------------------------------------------------------------------------
# 3. Policy Agent Entry Point
# ---------------------------------------------------------------------------

def retrieve_policy(
    query: str,
    request_type: Optional[str] = None,
) -> Dict[str, Any]:
    """Main entry point for the Policy Agent.

    Retrieves relevant policy passages for a given query and request type.

    Parameters:
    - query: The search query (e.g., "deferral conditions", "payment change reasons")
    - request_type: Optional request type to prioritize relevant policies

    Returns:
    - Dict with passages, references, explanation, and no_evidence flag
    """
    return search_and_explain(query=query, request_type=request_type)


# ---------------------------------------------------------------------------
# Test Harness
# ---------------------------------------------------------------------------

def _quick_tests() -> None:
    """Phase 3 sanity checks for the Policy Agent."""

    # Test 1: Search with request_type filter
    print("\n1. Test search with request_type filter...")
    result = search_policies("deferral conditions", request_type="payment_deferral")
    assert "results" in result
    assert "no_evidence" in result
    print(f"PASS: search_policies with request_type filter works")

    # Test 2: Search without filter
    print("\n2. Test search without filter...")
    result = search_policies("deferral")
    assert "results" in result
    print(f"PASS: search_policies without filter works")

    # Test 3: search_and_explain
    print("\n3. Test search_and_explain...")
    result = search_and_explain("deferral conditions", "payment_deferral")
    assert "passages" in result
    assert "references" in result
    assert "explanation" in result
    assert "no_evidence" in result
    assert "limitations" in result
    print(f"PASS: search_and_explain returns structured findings")

    # Test 4: Different request types
    print("\n4. Different request types...")
    for rt in ["payment_change", "payment_deferral", "payment_date_change", "loan_modification", "documents_needed"]:
        result = search_policies("test query", request_type=rt)
        assert "results" in result
    print("PASS: All 5 request types handled")

    # Test 5: Missing evidence handling
    print("\n5. Missing evidence handling...")
    result = search_policies("quantum computing policy", n_results=4)
    assert "results" in result
    assert "no_evidence" in result
    print(f"PASS: Missing evidence handled (no_evidence={result['no_evidence']})")

    # Test 5: retrieve_policy entry point
    print("\n5. retrieve_policy entry point...")
    result = retrieve_policy("deferral conditions", "payment_deferral")
    assert "passages" in result
    assert "references" in result
    print(f"PASS: retrieve_policy entry point works")

    print("\nAll _quick_tests passed!")


if __name__ == "__main__":
    _quick_tests()
