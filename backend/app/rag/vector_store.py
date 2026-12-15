from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Dict, List, Optional

import chromadb
from chromadb.config import Settings
from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2

from backend.app.core.config import get_settings
from backend.app.rag.pdf_loader import (
    DEFAULT_CHUNK_OVERLAP,
    DEFAULT_CHUNK_SIZE,
    chunk_text,
    load_all_policies,
    normalize_pdf_text,
)


# ---------------------------------------------------------------------------
# Project-root-relative persistent ChromaDB configuration
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_POLICIES_DIR = PROJECT_ROOT / "backend" / "data" / "policies"
POLICY_CHUNK_COLLECTION = "policy_chunks"
DISTANCE_METRIC = "cosine"
NO_EVIDENCE_DISTANCE_THRESHOLD = 0.75

_EMBEDDING_FUNCTION: Optional[ONNXMiniLM_L6_V2] = None
_CLIENT_CACHE: Dict[Path, chromadb.ClientAPI] = {}


def get_chroma_db_path() -> Path:
    """Resolve the persistent ChromaDB directory relative to the project root."""
    configured = get_settings()["chroma_db_path"]
    path = Path(configured)
    if not path.is_absolute():
        path = (PROJECT_ROOT / path).resolve()
    return path


def _get_embedding_function() -> ONNXMiniLM_L6_V2:
    """Return the shared cached ONNX all-MiniLM-L6-v2 embedding function."""
    global _EMBEDDING_FUNCTION
    if _EMBEDDING_FUNCTION is None:
        _EMBEDDING_FUNCTION = ONNXMiniLM_L6_V2()
    return _EMBEDDING_FUNCTION


def _get_client() -> chromadb.ClientAPI:
    """Create or reuse a PersistentClient backed by the project-root ./chroma_db directory."""
    db_path = get_chroma_db_path()
    db_path.mkdir(parents=True, exist_ok=True)
    cached = _CLIENT_CACHE.get(db_path)
    if cached is not None:
        return cached
    client = chromadb.PersistentClient(path=str(db_path))
    _CLIENT_CACHE[db_path] = client
    return client


def _get_collection(client: Optional[chromadb.ClientAPI] = None) -> "chromadb.Collection":
    active_client = client or _get_client()
    return active_client.get_or_create_collection(
        name=POLICY_CHUNK_COLLECTION,
        embedding_function=_get_embedding_function(),
        metadata={
            "description": "Policy chunks for RAG retrieval",
            "hnsw:space": DISTANCE_METRIC,
        },
    )


def _embed_texts(texts: List[str]) -> List[List[float]]:
    """Embed texts using the exact same ONNX all-MiniLM-L6-v2 model for index & query."""
    ef = _get_embedding_function()
    embeddings = ef(texts)
    return [
        emb.tolist() if hasattr(emb, "tolist") else [float(x) for x in emb]
        for emb in embeddings
    ]


def _chunk_id(filename: str, page: int, chunk_index: int) -> str:
    key = f"{filename}:{page}:{chunk_index}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def index_policy_policies(policies_dir: Optional[Path] = None) -> Dict[str, int]:
    """Load, chunk per-page, embed, and idempotently upsert all policy PDFs."""
    collection = _get_collection()
    indexed_counts: Dict[str, int] = {}
    target_dir = Path(policies_dir) if policies_dir else DEFAULT_POLICIES_DIR
    if not target_dir.is_absolute():
        target_dir = (PROJECT_ROOT / target_dir).resolve()

    results = load_all_policies(target_dir)

    for filename, pdf_result in results.items():
        if not pdf_result.success:
            print(f"[index] Skipping {filename}: {pdf_result.errors}")
            indexed_counts[filename] = 0
            continue

        page_entries = pdf_result.page_texts
        if not page_entries and pdf_result.text.strip():
            page_entries = [{"page": 1, "text": pdf_result.text}]

        if not page_entries:
            print(f"[index] {filename}: no extractable text")
            indexed_counts[filename] = 0
            continue

        ids: List[str] = []
        metadatas: List[Dict[str, Any]] = []
        documents: List[str] = []

        for page_entry in page_entries:
            page_num = int(page_entry["page"])
            page_text = page_entry["text"]
            chunks = chunk_text(
                page_text,
                chunk_size=DEFAULT_CHUNK_SIZE,
                chunk_overlap=DEFAULT_CHUNK_OVERLAP,
            )
            for chunk_idx, chunk in enumerate(chunks):
                ids.append(_chunk_id(filename, page_num, chunk_idx))
                metadatas.append({
                    "filename": filename,
                    "page": page_num,
                    "chunk_index": chunk_idx,
                    "char_start": chunk["char_start"],
                    "char_end": chunk["char_end"],
                    "paragraphs": chunk["paragraphs"],
                })
                documents.append(chunk["text"])

        if not documents:
            indexed_counts[filename] = 0
            continue

        embeddings = _embed_texts(documents)
        collection.upsert(
            ids=ids,
            embeddings=embeddings,
            metadatas=metadatas,
            documents=documents,
        )
        indexed_counts[filename] = len(documents)
        print(f"[index] {filename}: {len(documents)} chunks upserted")

    return indexed_counts


def search_policies(
    query: str,
    n_results: int = 4,
    where: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Search persistent policy chunks using the shared ONNX MiniLM embedding model."""
    if not query or not query.strip():
        return {"results": [], "no_evidence": True, "query": query}

    collection = _get_collection()
    count = collection.count()
    if count == 0:
        return {"results": [], "no_evidence": True, "query": query}

    effective_n = max(1, min(n_results, count))
    query_embeddings = _embed_texts([query])
    results = collection.query(
        query_embeddings=query_embeddings,
        n_results=effective_n,
        where=where,
        include=["documents", "metadatas", "distances"],
    )

    raw_documents = results.get("documents", [])
    raw_metadatas = results.get("metadatas", [])
    raw_distances = results.get("distances", [])

    documents = raw_documents[0] if isinstance(raw_documents, list) and raw_documents else []
    metadatas = raw_metadatas[0] if isinstance(raw_metadatas, list) and raw_metadatas else []
    distances = raw_distances[0] if isinstance(raw_distances, list) and raw_distances else []

    formatted_results: List[Dict[str, Any]] = []
    for i in range(min(len(documents), len(metadatas), len(distances))):
        doc_text = documents[i] if i < len(documents) else ""
        metadata = metadatas[i] if i < len(metadatas) else {}
        distance = distances[i] if i < len(distances) else 1.0

        page = metadata.get("page", 0) if isinstance(metadata, dict) else 0
        filename = metadata.get("filename", "unknown") if isinstance(metadata, dict) else "unknown"

        formatted_results.append({
            "text": normalize_pdf_text(doc_text) if doc_text else "",
            "filename": filename,
            "page": page,
            "distance": float(distance),
            "metadata": metadata if isinstance(metadata, dict) else {},
        })

    no_evidence = (
        len(formatted_results) == 0
        or formatted_results[0]["distance"] > NO_EVIDENCE_DISTANCE_THRESHOLD
    )

    return {
        "results": formatted_results,
        "no_evidence": no_evidence,
        "query": query,
    }


def get_chunk_stats() -> Dict[str, Any]:
    collection = _get_collection()
    count = collection.count()
    metadata = collection.metadata or {}
    return {
        "total_chunks": count,
        "collection_name": POLICY_CHUNK_COLLECTION,
        "persistent_path": str(get_chroma_db_path()),
        "distance_metric": metadata.get("hnsw:space", "l2"),
    }


def reset_collection() -> None:
    client = _get_client()
    try:
        client.delete_collection(name=POLICY_CHUNK_COLLECTION)
        print("[reset_collection] Collection deleted")
    except Exception as e:
        print(f"[reset_collection] Could not delete collection: {e}")
