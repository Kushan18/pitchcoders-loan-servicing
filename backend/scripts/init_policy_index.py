"""Idempotently initialize or re-index the fictional demo policy PDFs into ChromaDB.

Usage:
    python -m backend.scripts.init_policy_index              # indexes only if collection is empty
    python -m backend.scripts.init_policy_index --force      # idempotently re-indexes & refreshes metadata
    python -m backend.scripts.init_policy_index --db-path X  # target a specific ChromaDB directory
"""
from __future__ import annotations

import argparse
from pathlib import Path

from backend.app.rag.vector_store import get_chunk_stats, index_policy_documents


def main() -> int:
    parser = argparse.ArgumentParser(description="Initialize or refresh the ChromaDB demo policy index.")
    parser.add_argument("--force", action="store_true", help="Re-index even if chunks already exist.")
    parser.add_argument("--db-path", type=Path, default=None, help="Optional ChromaDB directory override.")
    parser.add_argument("--doc-version", default="demo-v1", help="Metadata doc_version tag.")
    args = parser.parse_args()

    stats_before = get_chunk_stats(db_path=args.db_path)
    if not args.force and stats_before["total_chunks"] > 0:
        print(
            f"Policy index already initialized with {stats_before['total_chunks']} chunks "
            f"at {stats_before['persistent_path']}. Pass --force to refresh metadata."
        )
        return 0

    counts = index_policy_documents(doc_version=args.doc_version, db_path=args.db_path)
    stats_after = get_chunk_stats(db_path=args.db_path)
    print(f"Indexed files: {counts}")
    print(f"Total chunks after indexing: {stats_after['total_chunks']} at {stats_after['persistent_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
