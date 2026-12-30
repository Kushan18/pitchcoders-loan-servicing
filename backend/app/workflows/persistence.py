from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver

from backend.app.core.config import get_workflow_db_path
from backend.app.workflows.state import (
    ReviewStage,
    StateStatus,
    create_state,
    deserialize_state,
    serialize_state,
    validate_transition,
)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_WORKFLOW_DB_PATH = PROJECT_ROOT / "backend" / "data" / "workflow" / "loan_servicing.db"
CURRENT_SCHEMA_VERSION = 3


class PersistenceError(Exception):
    """Base error for workflow persistence operations."""


class ConcurrencyConflictError(PersistenceError):
    """Raised when an optimistic CAS update detects a concurrent modification."""


class IdempotencyConflictError(PersistenceError):
    """Raised when an Idempotency-Key is reused with a different request payload."""


class RequestNotFoundError(PersistenceError):
    """Raised when a request_id does not exist in workflow storage."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_default(obj: Any) -> Any:
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, date):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, StateStatus):
        return obj.value
    if isinstance(obj, ReviewStage):
        return obj.value
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def _dumps(data: Any) -> str:
    return json.dumps(data, default=_json_default, sort_keys=True)


def _payload_hash(customer_id: str, request_type: str, context: Optional[Dict[str, Any]]) -> str:
    canonical = json.dumps(
        {
            "customer_id": customer_id,
            "request_type": request_type,
            "context": context or {},
        },
        sort_keys=True,
        default=_json_default,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _deserialize_row_state(state_json: str, status_str: str, version: int) -> Dict[str, Any]:
    raw = json.loads(state_json)
    state = deserialize_state(raw)
    state["status"] = StateStatus(status_str)
    state["version"] = int(version)
    return state


def _resolve_db_path(db_path: Optional[Path] = None) -> Path:
    return Path(db_path) if db_path else get_workflow_db_path()


def get_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """Open a SQLite connection configured for multi-process WAL concurrency."""
    target = _resolve_db_path(db_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(
        str(target),
        timeout=30.0,
        isolation_level=None,  # explicit BEGIN IMMEDIATE / COMMIT / ROLLBACK
        check_same_thread=False,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=10000;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


@contextmanager
def get_sqlite_saver(db_path: Optional[Path] = None) -> Iterator[SqliteSaver]:
    """Yield an official LangGraph SqliteSaver sharing the WAL-configured SQLite DB."""
    conn = get_connection(db_path)
    try:
        serde = JsonPlusSerializer(
            allowed_msgpack_modules=[
                ("backend.app.workflows.state", "StateStatus"),
                ("backend.app.workflows.state", "ReviewStage"),
            ]
        )
        saver = SqliteSaver(conn, serde=serde)
        saver.setup()
        yield saver
    finally:
        conn.close()


def _create_pre_migration_backup(db_path: Path) -> Optional[Path]:
    """Create an integrity-verified online SQLite backup before applying pending migrations."""
    if not db_path.exists() or db_path.stat().st_size == 0:
        return None
    backup_dir = db_path.parent / "pre_migration_backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    backup_path = backup_dir / f"{db_path.stem}_pre_migration_{ts}.db"

    src_conn = sqlite3.connect(str(db_path))
    dst_conn = sqlite3.connect(str(backup_path))
    try:
        with dst_conn:
            src_conn.backup(dst_conn)
        check = dst_conn.execute("PRAGMA integrity_check;").fetchone()
        if not check or check[0] != "ok":
            raise PersistenceError(f"Pre-migration backup integrity check failed: {check}")
    finally:
        dst_conn.close()
        src_conn.close()
    return backup_path


_MIGRATION_V1_SQL = """
CREATE TABLE IF NOT EXISTS requests (
    request_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL,
    loan_id TEXT,
    request_type TEXT NOT NULL,
    status TEXT NOT NULL,
    review_stage TEXT NOT NULL DEFAULT 'not_started',
    lsa_review_completed INTEGER NOT NULL DEFAULT 0,
    escalation_required INTEGER NOT NULL DEFAULT 0,
    version INTEGER NOT NULL DEFAULT 1,
    state_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_requests_customer ON requests(customer_id);
CREATE INDEX IF NOT EXISTS idx_requests_status ON requests(status);

CREATE TABLE IF NOT EXISTS audit_events (
    event_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL REFERENCES requests(request_id),
    sequence_no INTEGER NOT NULL,
    timestamp TEXT NOT NULL,
    event_type TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    actor_role TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT,
    idempotency_key TEXT,
    summary TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    UNIQUE(request_id, sequence_no)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_audit_req_idem
    ON audit_events(request_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;

CREATE TRIGGER IF NOT EXISTS prevent_audit_events_update
BEFORE UPDATE ON audit_events
BEGIN
    SELECT RAISE(ABORT, 'audit_events are append-only and cannot be updated');
END;

CREATE TRIGGER IF NOT EXISTS prevent_audit_events_delete
BEFORE DELETE ON audit_events
BEGIN
    SELECT RAISE(ABORT, 'audit_events are append-only and cannot be deleted');
END;

CREATE TABLE IF NOT EXISTS clarifications (
    clarification_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL REFERENCES requests(request_id),
    requested_by TEXT NOT NULL,
    requested_role TEXT NOT NULL,
    prompt TEXT NOT NULL,
    missing_fields_json TEXT NOT NULL,
    response_json TEXT,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    answered_at TEXT
);

CREATE TABLE IF NOT EXISTS notifications (
    notification_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL REFERENCES requests(request_id),
    customer_id TEXT NOT NULL,
    status_at_notification TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TEXT NOT NULL,
    read_at TEXT
);

CREATE TABLE IF NOT EXISTS idempotency_keys (
    idempotency_key TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL,
    request_type TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    request_id TEXT NOT NULL REFERENCES requests(request_id),
    created_at TEXT NOT NULL
);
"""

_MIGRATION_V2_SQL = """
CREATE INDEX IF NOT EXISTS idx_requests_review_stage ON requests(review_stage);
CREATE INDEX IF NOT EXISTS idx_requests_type ON requests(request_type);
CREATE INDEX IF NOT EXISTS idx_requests_created_at ON requests(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_requests_escalation ON requests(escalation_required);
CREATE INDEX IF NOT EXISTS idx_audit_actor ON audit_events(actor_id, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_clarifications_req_status ON clarifications(request_id, status);
CREATE INDEX IF NOT EXISTS idx_notifications_request ON notifications(request_id, created_at ASC);
CREATE INDEX IF NOT EXISTS idx_notifications_customer ON notifications(customer_id, created_at DESC);

CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL,
    customer_id TEXT,
    display_name TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    is_demo_account INTEGER NOT NULL DEFAULT 0,
    failed_login_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_users_role ON users(role);
CREATE INDEX IF NOT EXISTS idx_users_customer_id ON users(customer_id);

CREATE TABLE IF NOT EXISTS revoked_tokens (
    jti TEXT PRIMARY KEY,
    actor_id TEXT NOT NULL,
    expires_at INTEGER NOT NULL,
    revoked_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_revoked_tokens_exp ON revoked_tokens(expires_at);

CREATE TABLE IF NOT EXISTS refresh_tokens (
    token_hash TEXT PRIMARY KEY,
    jti TEXT NOT NULL UNIQUE,
    actor_id TEXT NOT NULL,
    role TEXT NOT NULL,
    customer_id TEXT,
    env TEXT NOT NULL,
    expires_at INTEGER NOT NULL,
    revoked INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_refresh_tokens_actor ON refresh_tokens(actor_id);

CREATE TABLE IF NOT EXISTS uploaded_documents (
    document_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL,
    loan_id TEXT,
    request_id TEXT,
    document_category TEXT NOT NULL,
    original_filename TEXT NOT NULL,
    stored_filename TEXT NOT NULL,
    storage_provider TEXT NOT NULL DEFAULT 'local',
    storage_key TEXT NOT NULL,
    content_type TEXT NOT NULL,
    file_size_bytes INTEGER NOT NULL,
    sha256_hash TEXT NOT NULL,
    verification_status TEXT NOT NULL DEFAULT 'pending',
    uploaded_by TEXT NOT NULL,
    uploaded_role TEXT NOT NULL,
    verified_by TEXT,
    verified_at TEXT,
    verification_notes TEXT,
    expiry_date TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_uploaded_docs_customer ON uploaded_documents(customer_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_uploaded_docs_loan ON uploaded_documents(loan_id);
CREATE INDEX IF NOT EXISTS idx_uploaded_docs_request ON uploaded_documents(request_id);
CREATE INDEX IF NOT EXISTS idx_uploaded_docs_status ON uploaded_documents(verification_status);
"""

_MIGRATION_V3_SQL = """
CREATE TABLE IF NOT EXISTS loan_payments (
    payment_id TEXT PRIMARY KEY,
    loan_id TEXT NOT NULL,
    customer_id TEXT NOT NULL,
    period_number INTEGER NOT NULL,
    due_date TEXT,
    paid_date TEXT,
    scheduled_emi REAL,
    amount_paid REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'confirmed',
    payment_change_reason TEXT,
    payment_change_evidence INTEGER,
    source TEXT NOT NULL DEFAULT 'ledger',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_loan_payments_loan_period ON loan_payments(loan_id, period_number);
CREATE INDEX IF NOT EXISTS idx_loan_payments_customer ON loan_payments(customer_id);
CREATE INDEX IF NOT EXISTS idx_loan_payments_status ON loan_payments(status);

CREATE TABLE IF NOT EXISTS loan_rate_revisions (
    revision_id TEXT PRIMARY KEY,
    loan_id TEXT NOT NULL,
    effective_date TEXT NOT NULL,
    annual_rate REAL NOT NULL,
    reason TEXT,
    source_reference TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(loan_id, effective_date, annual_rate)
);

CREATE INDEX IF NOT EXISTS idx_rate_revisions_loan_date ON loan_rate_revisions(loan_id, effective_date);
"""

MIGRATIONS: List[Tuple[int, str, str]] = [
    (1, "001_initial_workflow_schema", _MIGRATION_V1_SQL),
    (2, "002_auth_sessions_and_document_uploads", _MIGRATION_V2_SQL),
    (3, "003_loan_payments_and_rate_revisions", _MIGRATION_V3_SQL),
]


def _run_sql_statements_in_tx(conn: sqlite3.Connection, sql_script: str) -> None:
    """Execute SQL statements sequentially inside an active transaction without auto-commit.

    Handles both multi-line triggers (BEGIN ... END;) and single-line semicolon-separated
    statements while preserving BEGIN IMMEDIATE / ROLLBACK atomicity.
    """
    buffer = ""
    for line in sql_script.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        # Handle single-line multi-statement lines safely outside trigger blocks
        if not buffer and ";" in line and "BEGIN" not in line.upper():
            for chunk in line.split(";"):
                stmt = chunk.strip()
                if stmt:
                    conn.execute(stmt)
            continue
        buffer += line + "\n"
        if sqlite3.complete_statement(buffer):
            stmt = buffer.strip()
            if stmt:
                conn.execute(stmt)
            buffer = ""
    if buffer.strip():
        conn.execute(buffer.strip())


def apply_migrations(
    db_path: Optional[Path] = None,
    *,
    migrations: Optional[List[Tuple[int, str, str]]] = None,
    backup_before_migrate: bool = True,
) -> Dict[str, Any]:
    """Apply pending SQLite migrations in ascending order with backup & transactional rollback."""
    target = _resolve_db_path(db_path)
    migration_list = sorted(migrations if migrations is not None else MIGRATIONS, key=lambda item: item[0])
    conn = get_connection(target)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                applied_at TEXT NOT NULL
            )
            """
        )
        applied_rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
        applied_versions = {int(r["version"]) for r in applied_rows}
        has_existing_tables = (
            conn.execute(
                "SELECT COUNT(*) AS cnt FROM sqlite_master WHERE type='table' AND name != 'schema_migrations'"
            ).fetchone()["cnt"]
            > 0
        )
    finally:
        conn.close()

    pending = [m for m in migration_list if m[0] not in applied_versions]
    backup_path: Optional[Path] = None
    if pending and has_existing_tables and backup_before_migrate:
        backup_path = _create_pre_migration_backup(target)

    newly_applied: List[int] = []
    if pending:
        conn = get_connection(target)
        try:
            for version, name, sql_script in pending:
                conn.execute("BEGIN IMMEDIATE;")
                try:
                    _run_sql_statements_in_tx(conn, sql_script)
                    conn.execute(
                        "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                        (version, name, _utc_now_iso()),
                    )
                    conn.execute("COMMIT;")
                    newly_applied.append(version)
                except Exception:
                    try:
                        conn.execute("ROLLBACK;")
                    except sqlite3.Error:
                        pass
                    raise
        finally:
            conn.close()

    return {
        "db_path": str(target),
        "applied": newly_applied,
        "already_applied": sorted(applied_versions),
        "backup_path": str(backup_path) if backup_path else None,
    }


def init_db(db_path: Optional[Path] = None) -> Path:
    """Initialize workflow tables, indexes, append-only audit triggers, and ordered migrations."""
    target = _resolve_db_path(db_path)
    apply_migrations(target)
    with get_sqlite_saver(target):
        pass
    return target


class WorkflowStore:
    """Multi-process-safe SQLite store for requests, CAS state updates, audit, and notifications."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = _resolve_db_path(db_path)
        init_db(self.db_path)

    def get_schema_version(self) -> int:
        with self._read_conn() as conn:
            row = conn.execute("SELECT COALESCE(MAX(version), 0) AS ver FROM schema_migrations").fetchone()
            return int(row["ver"]) if row else 0

    def check_health(self) -> bool:
        """Verify live SQLite connectivity and schema availability."""
        with self._read_conn() as conn:
            row = conn.execute("SELECT 1 AS ok").fetchone()
            table = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='requests'"
            ).fetchone()
            return bool(row and row["ok"] == 1 and table is not None)

    @contextmanager
    def _write_tx(self) -> Iterator[sqlite3.Connection]:
        conn = get_connection(self.db_path)
        try:
            conn.execute("BEGIN IMMEDIATE;")
            yield conn
            conn.execute("COMMIT;")
        except Exception:
            try:
                conn.execute("ROLLBACK;")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()

    @contextmanager
    def _read_conn(self) -> Iterator[sqlite3.Connection]:
        conn = get_connection(self.db_path)
        try:
            yield conn
        finally:
            conn.close()

    def _insert_audit_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        request_id: str,
        event_type: str,
        actor_id: str,
        actor_role: str,
        summary: str,
        from_status: Optional[str] = None,
        to_status: Optional[str] = None,
        payload: Optional[Dict[str, Any]] = None,
        idempotency_key: Optional[str] = None,
        timestamp: Optional[str] = None,
    ) -> Optional[str]:
        if idempotency_key:
            existing = conn.execute(
                "SELECT event_id FROM audit_events WHERE request_id = ? AND idempotency_key = ?",
                (request_id, idempotency_key),
            ).fetchone()
            if existing is not None:
                return None

        seq_row = conn.execute(
            "SELECT COALESCE(MAX(sequence_no), 0) + 1 AS next_seq FROM audit_events WHERE request_id = ?",
            (request_id,),
        ).fetchone()
        next_seq = int(seq_row["next_seq"])
        event_id = str(uuid.uuid4())
        ts = timestamp or _utc_now_iso()
        conn.execute(
            """
            INSERT INTO audit_events (
                event_id, request_id, sequence_no, timestamp, event_type,
                actor_id, actor_role, from_status, to_status,
                idempotency_key, summary, payload_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id,
                request_id,
                next_seq,
                ts,
                event_type,
                actor_id,
                actor_role,
                from_status,
                to_status,
                idempotency_key,
                summary,
                _dumps(payload or {}),
            ),
        )
        return event_id

    def create_request(
        self,
        customer_id: str,
        request_type: str,
        context: Optional[Dict[str, Any]] = None,
        loan_id: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        actor_id: Optional[str] = None,
        actor_role: str = "customer",
    ) -> Tuple[Dict[str, Any], bool]:
        """Create a new request atomically or return existing request if idempotency_key matches.

        Returns (record_dict, created_new).
        """
        req_hash = _payload_hash(customer_id, request_type, context)
        now = datetime.now(timezone.utc)
        now_iso = now.isoformat()

        with self._write_tx() as conn:
            if idempotency_key:
                idem = conn.execute(
                    "SELECT * FROM idempotency_keys WHERE idempotency_key = ?",
                    (idempotency_key,),
                ).fetchone()
                if idem is not None:
                    if idem["payload_hash"] != req_hash:
                        raise IdempotencyConflictError(
                            f"Idempotency-Key '{idempotency_key}' already used with a different payload"
                        )
                    row = conn.execute(
                        "SELECT * FROM requests WHERE request_id = ?",
                        (idem["request_id"],),
                    ).fetchone()
                    if row is None:
                        raise RequestNotFoundError(f"Request {idem['request_id']} missing")
                    return self._row_to_record(row), False

            request_id = str(uuid.uuid4())
            inferred_loan_id = loan_id or (context.get("loan_id") if isinstance(context, dict) else None)
            state = create_state(
                request_id=request_id,
                customer_id=customer_id,
                loan_id=inferred_loan_id,
                request_type=request_type,
                context=context or {},
                status=StateStatus.SUBMITTED,
                review_stage=ReviewStage.NOT_STARTED.value,
                version=1,
                created_at=now,
                updated_at=now,
            )
            state_json = _dumps(serialize_state(state))

            conn.execute(
                """
                INSERT INTO requests (
                    request_id, customer_id, loan_id, request_type, status,
                    review_stage, lsa_review_completed, escalation_required,
                    version, state_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 0, 0, 1, ?, ?, ?)
                """,
                (
                    request_id,
                    customer_id,
                    inferred_loan_id,
                    request_type,
                    StateStatus.SUBMITTED.value,
                    ReviewStage.NOT_STARTED.value,
                    state_json,
                    now_iso,
                    now_iso,
                ),
            )

            if idempotency_key:
                conn.execute(
                    """
                    INSERT INTO idempotency_keys (
                        idempotency_key, customer_id, request_type, payload_hash, request_id, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (idempotency_key, customer_id, request_type, req_hash, request_id, now_iso),
                )

            self._insert_audit_in_tx(
                conn,
                request_id=request_id,
                event_type="request_submitted",
                actor_id=actor_id or customer_id,
                actor_role=actor_role,
                from_status=None,
                to_status=StateStatus.SUBMITTED.value,
                summary=f"Request submitted for '{request_type}'.",
                payload={"customer_id": customer_id, "loan_id": inferred_loan_id, "context": context or {}},
                idempotency_key=f"submit:{request_id}",
                timestamp=now_iso,
            )

            row = conn.execute("SELECT * FROM requests WHERE request_id = ?", (request_id,)).fetchone()
            return self._row_to_record(row), True

    def _row_to_record(self, row: sqlite3.Row) -> Dict[str, Any]:
        state = _deserialize_row_state(row["state_json"], row["status"], row["version"])
        return {
            "request_id": row["request_id"],
            "customer_id": row["customer_id"],
            "loan_id": row["loan_id"],
            "request_type": row["request_type"],
            "status": row["status"],
            "review_stage": row["review_stage"],
            "lsa_review_completed": bool(row["lsa_review_completed"]),
            "escalation_required": bool(row["escalation_required"]),
            "version": int(row["version"]),
            "state": state,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def get_request(self, request_id: str) -> Dict[str, Any]:
        with self._read_conn() as conn:
            row = conn.execute("SELECT * FROM requests WHERE request_id = ?", (request_id,)).fetchone()
            if row is None:
                raise RequestNotFoundError(f"Request {request_id} not found")
            return self._row_to_record(row)

    def _build_request_filters(
        self,
        customer_id: Optional[str] = None,
        status: Optional[str] = None,
        review_stage: Optional[str] = None,
        request_type: Optional[str] = None,
        escalated_only: bool = False,
        search: Optional[str] = None,
    ) -> Tuple[str, List[Any]]:
        clauses: List[str] = []
        params: List[Any] = []
        if customer_id is not None:
            clauses.append("customer_id = ?")
            params.append(customer_id)
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        if review_stage is not None:
            clauses.append("review_stage = ?")
            params.append(review_stage)
        if request_type is not None:
            clauses.append("request_type = ?")
            params.append(request_type)
        if escalated_only:
            clauses.append("escalation_required = 1")
        if search and search.strip():
            like = f"%{search.strip()}%"
            clauses.append(
                "(request_id LIKE ? OR customer_id LIKE ? OR COALESCE(loan_id, '') LIKE ? OR request_type LIKE ?)"
            )
            params.extend([like, like, like, like])
        where_sql = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        return where_sql, params

    def count_requests(
        self,
        customer_id: Optional[str] = None,
        status: Optional[str] = None,
        review_stage: Optional[str] = None,
        request_type: Optional[str] = None,
        escalated_only: bool = False,
        search: Optional[str] = None,
    ) -> int:
        where_sql, params = self._build_request_filters(
            customer_id=customer_id,
            status=status,
            review_stage=review_stage,
            request_type=request_type,
            escalated_only=escalated_only,
            search=search,
        )
        with self._read_conn() as conn:
            row = conn.execute(f"SELECT COUNT(*) AS cnt FROM requests{where_sql}", tuple(params)).fetchone()
            return int(row["cnt"]) if row else 0

    def list_requests(
        self,
        customer_id: Optional[str] = None,
        status: Optional[str] = None,
        review_stage: Optional[str] = None,
        request_type: Optional[str] = None,
        escalated_only: bool = False,
        search: Optional[str] = None,
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        where_sql, params = self._build_request_filters(
            customer_id=customer_id,
            status=status,
            review_stage=review_stage,
            request_type=request_type,
            escalated_only=escalated_only,
            search=search,
        )
        sql = f"SELECT * FROM requests{where_sql} ORDER BY created_at DESC"
        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            params.extend([max(1, int(limit)), max(0, int(offset))])

        with self._read_conn() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()
            return [self._row_to_record(r) for r in rows]

    def update_request_cas(
        self,
        request_id: str,
        expected_version: int,
        new_state: Dict[str, Any],
        expected_status: Optional[str] = None,
        audit_events: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Atomically persist updated WorkflowState using optimistic CAS versioning."""
        with self._write_tx() as conn:
            row = conn.execute("SELECT * FROM requests WHERE request_id = ?", (request_id,)).fetchone()
            if row is None:
                raise RequestNotFoundError(f"Request {request_id} not found")

            current_status = row["status"]
            if expected_status is not None and current_status != expected_status:
                raise ConcurrencyConflictError(
                    f"Request {request_id} status is '{current_status}', expected '{expected_status}'"
                )

            raw_status = new_state.get("status", current_status)
            target_enum = validate_transition(current_status, raw_status)
            new_version = int(expected_version) + 1
            now_iso = _utc_now_iso()

            persisted_state = dict(new_state)
            persisted_state["status"] = target_enum
            persisted_state["version"] = new_version
            persisted_state["updated_at"] = now_iso
            review_stage = str(persisted_state.get("review_stage") or row["review_stage"])
            lsa_review = persisted_state.get("lsa_review")
            lsa_completed = 1 if isinstance(lsa_review, dict) and bool(lsa_review.get("completed")) else 0
            escalation_req = 1 if persisted_state.get("escalation_required") else 0
            loan_id = persisted_state.get("loan_id") or row["loan_id"]

            cursor = conn.execute(
                """
                UPDATE requests
                SET loan_id = ?,
                    status = ?,
                    review_stage = ?,
                    lsa_review_completed = ?,
                    escalation_required = ?,
                    version = ?,
                    state_json = ?,
                    updated_at = ?
                WHERE request_id = ? AND version = ?
                """,
                (
                    loan_id,
                    target_enum.value,
                    review_stage,
                    lsa_completed,
                    escalation_req,
                    new_version,
                    _dumps(serialize_state(persisted_state)),
                    now_iso,
                    request_id,
                    expected_version,
                ),
            )
            if cursor.rowcount != 1:
                raise ConcurrencyConflictError(
                    f"Concurrent modification detected for request {request_id} (expected version {expected_version})"
                )

            for ev in audit_events or []:
                self._insert_audit_in_tx(
                    conn,
                    request_id=request_id,
                    event_type=ev["event_type"],
                    actor_id=ev["actor_id"],
                    actor_role=ev["actor_role"],
                    from_status=ev.get("from_status"),
                    to_status=ev.get("to_status"),
                    summary=ev["summary"],
                    payload=ev.get("payload"),
                    idempotency_key=ev.get("idempotency_key"),
                    timestamp=ev.get("timestamp") or now_iso,
                )

            updated = conn.execute("SELECT * FROM requests WHERE request_id = ?", (request_id,)).fetchone()
            return self._row_to_record(updated)

    def append_audit_event(
        self,
        request_id: str,
        event_type: str,
        actor_id: str,
        actor_role: str,
        summary: str,
        from_status: Optional[str] = None,
        to_status: Optional[str] = None,
        payload: Optional[Dict[str, Any]] = None,
        idempotency_key: Optional[str] = None,
    ) -> Optional[str]:
        with self._write_tx() as conn:
            return self._insert_audit_in_tx(
                conn,
                request_id=request_id,
                event_type=event_type,
                actor_id=actor_id,
                actor_role=actor_role,
                summary=summary,
                from_status=from_status,
                to_status=to_status,
                payload=payload,
                idempotency_key=idempotency_key,
            )

    def get_audit_events(self, request_id: str) -> List[Dict[str, Any]]:
        with self._read_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_events WHERE request_id = ? ORDER BY sequence_no ASC",
                (request_id,),
            ).fetchall()
            return [
                {
                    "event_id": r["event_id"],
                    "request_id": r["request_id"],
                    "sequence_no": int(r["sequence_no"]),
                    "timestamp": r["timestamp"],
                    "event_type": r["event_type"],
                    "actor_id": r["actor_id"],
                    "actor_role": r["actor_role"],
                    "from_status": r["from_status"],
                    "to_status": r["to_status"],
                    "idempotency_key": r["idempotency_key"],
                    "summary": r["summary"],
                    "payload": json.loads(r["payload_json"]),
                }
                for r in rows
            ]

    def create_clarification(
        self,
        request_id: str,
        requested_by: str,
        requested_role: str,
        prompt: str,
        missing_fields: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        clar_id = str(uuid.uuid4())
        now_iso = _utc_now_iso()
        with self._write_tx() as conn:
            conn.execute(
                """
                INSERT INTO clarifications (
                    clarification_id, request_id, requested_by, requested_role,
                    prompt, missing_fields_json, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)
                """,
                (clar_id, request_id, requested_by, requested_role, prompt, _dumps(missing_fields or []), now_iso),
            )
        return {
            "clarification_id": clar_id,
            "request_id": request_id,
            "requested_by": requested_by,
            "requested_role": requested_role,
            "prompt": prompt,
            "missing_fields": missing_fields or [],
            "status": "pending",
            "created_at": now_iso,
        }

    def answer_clarification(
        self,
        request_id: str,
        response_payload: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        now_iso = _utc_now_iso()
        with self._write_tx() as conn:
            row = conn.execute(
                """
                SELECT * FROM clarifications
                WHERE request_id = ? AND status = 'pending'
                ORDER BY created_at DESC LIMIT 1
                """,
                (request_id,),
            ).fetchone()
            if row is None:
                return None
            conn.execute(
                """
                UPDATE clarifications
                SET response_json = ?, status = 'answered', answered_at = ?
                WHERE clarification_id = ?
                """,
                (_dumps(response_payload), now_iso, row["clarification_id"]),
            )
            return {
                "clarification_id": row["clarification_id"],
                "request_id": request_id,
                "response": response_payload,
                "status": "answered",
                "answered_at": now_iso,
            }

    def record_notification(
        self,
        request_id: str,
        customer_id: str,
        status_at_notification: str,
        message: str,
    ) -> Dict[str, Any]:
        """Record a customer status notification without mutating final request status."""
        notif_id = str(uuid.uuid4())
        now_iso = _utc_now_iso()
        with self._write_tx() as conn:
            conn.execute(
                """
                INSERT INTO notifications (
                    notification_id, request_id, customer_id,
                    status_at_notification, message, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (notif_id, request_id, customer_id, status_at_notification, message, now_iso),
            )
        return {
            "notification_id": notif_id,
            "request_id": request_id,
            "customer_id": customer_id,
            "status_at_notification": status_at_notification,
            "message": message,
            "created_at": now_iso,
        }

    def get_notifications(self, request_id: str) -> List[Dict[str, Any]]:
        with self._read_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM notifications WHERE request_id = ? ORDER BY created_at ASC",
                (request_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_notifications_for_requests(self, request_ids: Sequence[str]) -> List[Dict[str, Any]]:
        """Batch fetch notifications for multiple requests to avoid N+1 SQLite queries."""
        clean_ids = [rid for rid in request_ids if rid]
        if not clean_ids:
            return []
        placeholders = ",".join("?" for _ in clean_ids)
        with self._read_conn() as conn:
            rows = conn.execute(
                f"SELECT * FROM notifications WHERE request_id IN ({placeholders}) ORDER BY created_at DESC",
                tuple(clean_ids),
            ).fetchall()
            return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Users, token revocation, and refresh tokens (Phase 3)
    # ------------------------------------------------------------------

    def upsert_user(
        self,
        *,
        user_id: str,
        username: str,
        password_hash: str,
        role: str,
        display_name: str,
        customer_id: Optional[str] = None,
        is_demo_account: bool = False,
        is_active: bool = True,
    ) -> Dict[str, Any]:
        now_iso = _utc_now_iso()
        uname = username.strip().lower()
        with self._write_tx() as conn:
            existing = conn.execute("SELECT user_id FROM users WHERE username = ?", (uname,)).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO users (
                        user_id, username, password_hash, role, customer_id,
                        display_name, is_active, is_demo_account,
                        failed_login_attempts, locked_until, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, ?, ?)
                    """,
                    (
                        user_id,
                        uname,
                        password_hash,
                        role,
                        customer_id,
                        display_name,
                        1 if is_active else 0,
                        1 if is_demo_account else 0,
                        now_iso,
                        now_iso,
                    ),
                )
            else:
                conn.execute(
                    """
                    UPDATE users
                    SET password_hash = ?, role = ?, customer_id = ?, display_name = ?,
                        is_active = ?, is_demo_account = ?, updated_at = ?
                    WHERE username = ?
                    """,
                    (
                        password_hash,
                        role,
                        customer_id,
                        display_name,
                        1 if is_active else 0,
                        1 if is_demo_account else 0,
                        now_iso,
                        uname,
                    ),
                )
            row = conn.execute("SELECT * FROM users WHERE username = ?", (uname,)).fetchone()
            return dict(row)

    def get_user_by_username(self, username: str) -> Optional[Dict[str, Any]]:
        uname = username.strip().lower()
        with self._read_conn() as conn:
            row = conn.execute("SELECT * FROM users WHERE username = ?", (uname,)).fetchone()
            return dict(row) if row else None

    def get_user_by_id(self, user_id: str) -> Optional[Dict[str, Any]]:
        with self._read_conn() as conn:
            row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
            return dict(row) if row else None

    def record_login_failure(self, username: str, max_attempts: int = 5, lockout_seconds: int = 300) -> None:
        uname = username.strip().lower()
        now = datetime.now(timezone.utc)
        with self._write_tx() as conn:
            row = conn.execute(
                "SELECT failed_login_attempts FROM users WHERE username = ?",
                (uname,),
            ).fetchone()
            if row is None:
                return
            attempts = int(row["failed_login_attempts"]) + 1
            locked_until = None
            if attempts >= max_attempts:
                from datetime import timedelta

                locked_until = (now + timedelta(seconds=lockout_seconds)).isoformat()
            conn.execute(
                "UPDATE users SET failed_login_attempts = ?, locked_until = ?, updated_at = ? WHERE username = ?",
                (attempts, locked_until, now.isoformat(), uname),
            )

    def reset_login_failures(self, username: str) -> None:
        uname = username.strip().lower()
        with self._write_tx() as conn:
            conn.execute(
                "UPDATE users SET failed_login_attempts = 0, locked_until = NULL, updated_at = ? WHERE username = ?",
                (_utc_now_iso(), uname),
            )

    def revoke_token(self, jti: str, actor_id: str, expires_at: int) -> None:
        if not jti:
            return
        with self._write_tx() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO revoked_tokens (jti, actor_id, expires_at, revoked_at) VALUES (?, ?, ?, ?)",
                (jti, actor_id, int(expires_at), _utc_now_iso()),
            )

    def is_token_revoked(self, jti: str) -> bool:
        if not jti:
            return False
        with self._read_conn() as conn:
            row = conn.execute("SELECT 1 FROM revoked_tokens WHERE jti = ?", (jti,)).fetchone()
            return row is not None

    def store_refresh_token(
        self,
        *,
        token_hash: str,
        jti: str,
        actor_id: str,
        role: str,
        customer_id: Optional[str],
        env: str,
        expires_at: int,
    ) -> None:
        with self._write_tx() as conn:
            conn.execute(
                """
                INSERT INTO refresh_tokens (
                    token_hash, jti, actor_id, role, customer_id, env, expires_at, revoked, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (token_hash, jti, actor_id, role, customer_id, env, int(expires_at), _utc_now_iso()),
            )

    def consume_refresh_token(self, token_hash: str) -> Optional[Dict[str, Any]]:
        """Atomically look up and revoke a refresh token for single-use rotation."""
        with self._write_tx() as conn:
            row = conn.execute(
                "SELECT * FROM refresh_tokens WHERE token_hash = ?",
                (token_hash,),
            ).fetchone()
            if row is None or int(row["revoked"]) == 1:
                return None
            conn.execute("UPDATE refresh_tokens SET revoked = 1 WHERE token_hash = ?", (token_hash,))
            return dict(row)

    def revoke_refresh_token_by_hash(self, token_hash: str) -> None:
        with self._write_tx() as conn:
            conn.execute("UPDATE refresh_tokens SET revoked = 1 WHERE token_hash = ?", (token_hash,))

    # ------------------------------------------------------------------
    # Uploaded documents metadata & verification workflow (Phase 5)
    # ------------------------------------------------------------------

    def create_uploaded_document(self, record: Dict[str, Any]) -> Dict[str, Any]:
        now_iso = _utc_now_iso()
        doc_id = record.get("document_id") or f"UPL-{uuid.uuid4().hex[:12].upper()}"
        with self._write_tx() as conn:
            conn.execute(
                """
                INSERT INTO uploaded_documents (
                    document_id, customer_id, loan_id, request_id, document_category,
                    original_filename, stored_filename, storage_provider, storage_key,
                    content_type, file_size_bytes, sha256_hash, verification_status,
                    uploaded_by, uploaded_role, verified_by, verified_at,
                    verification_notes, expiry_date, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, NULL, ?, ?, ?)
                """,
                (
                    doc_id,
                    record["customer_id"],
                    record.get("loan_id"),
                    record.get("request_id"),
                    record["document_category"],
                    record["original_filename"],
                    record["stored_filename"],
                    record.get("storage_provider", "local"),
                    record["storage_key"],
                    record["content_type"],
                    int(record["file_size_bytes"]),
                    record["sha256_hash"],
                    "pending",  # NEVER auto-verified on upload
                    record["uploaded_by"],
                    record["uploaded_role"],
                    record.get("expiry_date"),
                    now_iso,
                    now_iso,
                ),
            )
            row = conn.execute("SELECT * FROM uploaded_documents WHERE document_id = ?", (doc_id,)).fetchone()
            return dict(row)

    def get_uploaded_document(self, document_id: str) -> Optional[Dict[str, Any]]:
        with self._read_conn() as conn:
            row = conn.execute("SELECT * FROM uploaded_documents WHERE document_id = ?", (document_id,)).fetchone()
            return dict(row) if row else None

    def list_uploaded_documents(
        self,
        *,
        customer_id: Optional[str] = None,
        loan_id: Optional[str] = None,
        request_id: Optional[str] = None,
        verification_status: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        clauses: List[str] = []
        params: List[Any] = []
        if customer_id:
            clauses.append("customer_id = ?")
            params.append(customer_id)
        if loan_id:
            clauses.append("loan_id = ?")
            params.append(loan_id)
        if request_id:
            clauses.append("request_id = ?")
            params.append(request_id)
        if verification_status:
            clauses.append("verification_status = ?")
            params.append(verification_status)
        where_sql = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._read_conn() as conn:
            rows = conn.execute(
                f"SELECT * FROM uploaded_documents{where_sql} ORDER BY created_at DESC",
                tuple(params),
            ).fetchall()
            return [dict(r) for r in rows]

    def update_uploaded_document_status(
        self,
        *,
        document_id: str,
        status: str,
        verified_by: str,
        notes: str = "",
    ) -> Optional[Dict[str, Any]]:
        now_iso = _utc_now_iso()
        with self._write_tx() as conn:
            existing = conn.execute(
                "SELECT document_id FROM uploaded_documents WHERE document_id = ?",
                (document_id,),
            ).fetchone()
            if existing is None:
                return None
            conn.execute(
                """
                UPDATE uploaded_documents
                SET verification_status = ?, verified_by = ?, verified_at = ?,
                    verification_notes = ?, updated_at = ?
                WHERE document_id = ?
                """,
                (status, verified_by, now_iso, notes, now_iso, document_id),
            )
            row = conn.execute("SELECT * FROM uploaded_documents WHERE document_id = ?", (document_id,)).fetchone()
            return dict(row)

    # ------------------------------------------------------------------
    # Loan payment ledger & dated rate revisions (Migration v3)
    # Kept strictly separate from loan-servicing requests.
    # ------------------------------------------------------------------

    def record_loan_payment(self, record: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
        """Idempotently persist a loan payment record keyed by payment_id.

        Returns `(row_dict, created)`. Existing payment_id returns `(existing, False)`.
        """
        payment_id = str(record["payment_id"]).strip()
        if not payment_id:
            raise ValueError("payment_id is required")
        now_iso = _utc_now_iso()
        evidence = record.get("payment_change_evidence")
        ev_int = None if evidence is None else (1 if bool(evidence) else 0)
        with self._write_tx() as conn:
            existing = conn.execute(
                "SELECT * FROM loan_payments WHERE payment_id = ?",
                (payment_id,),
            ).fetchone()
            if existing is not None:
                return dict(existing), False
            conn.execute(
                """
                INSERT INTO loan_payments (
                    payment_id, loan_id, customer_id, period_number, due_date, paid_date,
                    scheduled_emi, amount_paid, status, payment_change_reason,
                    payment_change_evidence, source, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payment_id,
                    str(record["loan_id"]).strip(),
                    str(record["customer_id"]).strip(),
                    int(record["period_number"]),
                    record.get("due_date"),
                    record.get("paid_date"),
                    float(record["scheduled_emi"]) if record.get("scheduled_emi") is not None else None,
                    float(record["amount_paid"]),
                    str(record.get("status") or "confirmed").strip().lower(),
                    record.get("payment_change_reason"),
                    ev_int,
                    str(record.get("source") or "ledger"),
                    now_iso,
                    now_iso,
                ),
            )
            row = conn.execute("SELECT * FROM loan_payments WHERE payment_id = ?", (payment_id,)).fetchone()
            return dict(row), True

    def list_loan_payments(
        self,
        *,
        loan_id: Optional[str] = None,
        customer_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        clauses: List[str] = []
        params: List[Any] = []
        if loan_id:
            clauses.append("loan_id = ?")
            params.append(loan_id)
        if customer_id:
            clauses.append("customer_id = ?")
            params.append(customer_id)
        where_sql = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._read_conn() as conn:
            rows = conn.execute(
                f"SELECT * FROM loan_payments{where_sql} ORDER BY period_number ASC, due_date ASC, payment_id ASC",
                tuple(params),
            ).fetchall()
            out: List[Dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                if d.get("payment_change_evidence") is not None:
                    d["payment_change_evidence"] = bool(d["payment_change_evidence"])
                out.append(d)
            return out

    def update_loan_payment_status(self, payment_id: str, status: str) -> Optional[Dict[str, Any]]:
        now_iso = _utc_now_iso()
        with self._write_tx() as conn:
            existing = conn.execute("SELECT payment_id FROM loan_payments WHERE payment_id = ?", (payment_id,)).fetchone()
            if existing is None:
                return None
            conn.execute(
                "UPDATE loan_payments SET status = ?, updated_at = ? WHERE payment_id = ?",
                (str(status).strip().lower(), now_iso, payment_id),
            )
            row = conn.execute("SELECT * FROM loan_payments WHERE payment_id = ?", (payment_id,)).fetchone()
            return dict(row)

    def record_rate_revision(
        self,
        *,
        loan_id: str,
        effective_date: str,
        annual_rate: float,
        reason: str = "",
        source_reference: str = "",
        revision_id: Optional[str] = None,
    ) -> Tuple[Dict[str, Any], bool]:
        """Idempotently record a verified dated interest-rate revision for a loan."""
        rid = revision_id or f"rev-{uuid.uuid4().hex[:12]}"
        now_iso = _utc_now_iso()
        with self._write_tx() as conn:
            existing = conn.execute(
                "SELECT * FROM loan_rate_revisions WHERE loan_id = ? AND effective_date = ? AND annual_rate = ?",
                (loan_id, effective_date, float(annual_rate)),
            ).fetchone()
            if existing is not None:
                return dict(existing), False
            conn.execute(
                """
                INSERT INTO loan_rate_revisions (
                    revision_id, loan_id, effective_date, annual_rate, reason, source_reference, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (rid, loan_id, effective_date, float(annual_rate), reason, source_reference, now_iso),
            )
            row = conn.execute("SELECT * FROM loan_rate_revisions WHERE revision_id = ?", (rid,)).fetchone()
            return dict(row), True

    def list_rate_revisions(self, loan_id: str) -> List[Dict[str, Any]]:
        with self._read_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM loan_rate_revisions WHERE loan_id = ? ORDER BY effective_date ASC, revision_id ASC",
                (loan_id,),
            ).fetchall()
            return [dict(r) for r in rows]
