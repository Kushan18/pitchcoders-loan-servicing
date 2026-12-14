from __future__ import annotations

import os
import hashlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pypdf

import chromadb
from chromadb.config import Settings

from backend.app.rag.pdf_loader import PDFLoadResult, load_all_policies, chunk_text, DEFAULT_CHUNK_SIZE, DEFAULT_CHUNK_OVERLAP


# ---------------------------------------------------------------------------
# ChromaDB settings
# ---------------------------------------------------------------------------
CHROMA_SETTINGS = Settings(
    chroma_persistent_root_path=os.getenv("CHROMA_DB_PATH", "./chroma_db"),
    anonymized_telemetry=False,
    allow_reset=True,
)

POLICY_CHUNK_COLLECTION = "policy_chunks"


def _get_collection() -> "chromadb.Collection":
    client = chromadb.Client(CHROMA_SETTINGS)
    try:
        return client.get_collection(name=POLICY_CHUNK_COLLECTION)
    except Exception:
        return client.create_collection(name=POLICY_CHUNK_COLLECTION, metadata={"description": "Policy chunks for RAG retrieval"})


def _embed_texts(texts: List[str]) -> np.ndarray:
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer("all-MiniLM-L6-v2")
    return model.encode(texts, show_progress_bar=False)


def _chunk_id(filename: str, page: int, chunk_index: int) -> str:
    key = f"{filename}:{page}:{chunk_index}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def index_policy_policies(policies_dir: Optional[Path] = None) -> Dict[str, int]:
    from backend.app.rag.pdf_loader import load_all_policies
    collection = _get_collection()
    indexed_counts: Dict[str, int] = {}
    results = load_all_policies(policies_dir or Path("backend/data/policies"))

    for filename, pdf_result in results.items():
        if not pdf_result.success:
            print(f"[index] Skipping {filename}: {pdf_result.errors}")
            indexed_counts[filename] = 0
            continue
        text = pdf_result.text
        if not text.strip():
            print(f"[index] {filename}: no extractable text")
            indexed_counts[filename] = 0
            continue

        chunks = chunk_text(text, chunk_size=DEFAULT_CHUNK_SIZE, chunk_overlap=DEFAULT_CHUNK_OVERLAP)
        if not chunks:
            indexed_counts[filename] = 0
            continue

        # Prepare records
        ids: List[str] = []
        metadatas: List[Dict[str, Any]] = []
        documents: List[str] = []
        embeddings: List[List[float]] = []

        for chunk_idx, chunk in enumerate(chunks):
            chunk_id = _chunk_id(filename, 1, chunk_idx)
            ids.append(chunk_id)

            metadat = {
                "filename": filename,
                "page": 1,
                "chunk_index": chunk_idx,
                "char_start": chunk["char_start"],
                "char_end": chunk["char_end"],
                "paragraphs": chunk["paragraphs"],
            }
            metadatas.append(metadat)
            documents.append(chunk["text"])

        # Embed all chunk texts
        chunk_texts = [c["text"] for c in chunks]
        emb_matrix = _embed_texts(chunk_texts)
        for i in range(len(chunks)):
            embeddings.append(emb_matrix[i].tolist())

        collection.add(ids=ids, embeddings=embeddings, metadatas=metadatas, documents=documents)
        indexed_counts[filename] = len(chunks)
        print(f"[index] {filename}: {len(chunks)} chunks indexed")

    return indexed_counts


def search_policies(query: str, n_results: int = 4, where: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    collection = _get_collection()
    results = collection.query(
        query_texts=[query],
        n_results=n_results,
        where=where,
        include=["documents", "metadatas", "distances"],
    )

    raw_documents = results.get("documents", [])
    raw_metadatas = results.get("metadatas", [])
    raw_distances = results.get("distances", )

    documents = raw_documents[0] if isinstance(raw_documents, list) and raw_documents else []
    metadatas = raw_metadatas[0] if isinstance(raw_metadatas, list) and raw_metadatas else []
    distances = raw_distances[0] if isinstance(raw_distances, list) and raw_distances else []

    formatted_results: List[Dict[str, Any]] = []
    for i in range(min(len(documents), len(metadatas), len(distances))):
        doc = doc_text = documents[i] if i < len(documents) else ""
        metadata = metadatas[i] if i < len(metadatas) else {}
        distance = distances[i] if i < len(distances) else 1.0

        page = metadata.get("page", 0) if isinstance(metadata, dict) else 0
        filename = metadata.get("filename", "unknown") if isinstance(metadata, dict) else "unknown"

        formatted_results.append({
            "text": doc_text if doc_text else "",
            "filename": filename,
            "page": page,
            "distance": float(distance),
            "metadata": metadata if isinstance(metadata, dict) else {},
        })

    no_evidence = len(formatted_results) == 0 or formatted_results[0]["distance"] > 0.75

    return {
        "results": formatted_results,
        "no_evidence": no_evidence,
        "query": query,
    }


def get_chunk_stats() -> Dict[str, Any]:
    collection = _get_collection()
    count = collection.count()
    return {"total_chunks": count, "collection_name": POLICY_CHUNK_COLLECTION, "persistent_path": os.getenv("CHROMA_DB_PATH", "./chroma_db")}


def reset_collection() -> None:
    client = chromadb.Client(Settings(chroma_persistent_root_path=os.getenv("CHROMA_DB_PATH", "./chroma_db")))
    try:
        client.delete_collection(name=POLICY_CHUNK_COLLECTION)
        print("[reset_collection] Collection deleted")
    except Exception as e:
        print(f"[reset_collection] Could not delete collection: {e}")
