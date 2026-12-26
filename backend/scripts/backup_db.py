"""Create a consistent SQLite backup using SQLite's online backup API.

Usage:
    python -m backend.scripts.backup_db
"""
from __future__ import annotations

import argparse
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from backend.app.core.config import get_workflow_db_path


def backup_sqlite_db(source_path: Path, backup_dir: Path) -> Path:
    if not source_path.exists():
        raise FileNotFoundError(f"Source database not found: {source_path}")
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    dest_path = backup_dir / f"{source_path.stem}_{ts}.db"

    src_conn = sqlite3.connect(str(source_path))
    dst_conn = sqlite3.connect(str(dest_path))
    try:
        with dst_conn:
            src_conn.backup(dst_conn)
        check = dst_conn.execute("PRAGMA integrity_check;").fetchone()
        if not check or check[0] != "ok":
            raise RuntimeError(f"Backup integrity check failed: {check}")
    finally:
        dst_conn.close()
        src_conn.close()
    return dest_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Create an integrity-verified SQLite backup.")
    parser.add_argument("--source", type=Path, default=get_workflow_db_path())
    parser.add_argument("--dest-dir", type=Path, default=Path("backend/data/backups"))
    args = parser.parse_args()
    out = backup_sqlite_db(args.source, args.dest_dir)
    print(f"Verified backup created: {out} ({out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
