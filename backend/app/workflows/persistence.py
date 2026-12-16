from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver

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


def get_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """Open a SQLite connection configured for multi-process WAL concurrency."""
    target = Path(db_path) if db_path else DEFAULT_WORKFLOW_DB_PATH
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


def init_db(db_path: Optional[Path] = None) -> Path:
    """Initialize workflow tables, indexes, and append-only audit triggers."""
    target = Path(db_path) if db_path else DEFAULT_WORKFLOW_DB_PATH
    conn = get_connection(target)
    try:
        conn.executescript(
            """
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
        )
    finally:
        conn.close()

    with get_sqlite_saver(target):
        pass
    return target


class WorkflowStore:
    """Multi-process-safe SQLite store for requests, CAS state updates, audit, and notifications."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = Path(db_path) if db_path else DEFAULT_WORKFLOW_DB_PATH
        init_db(self.db_path)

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

    def list_requests(
        self,
        customer_id: Optional[str] = None,
        status: Optional[str] = None,
        review_stage: Optional[str] = None,
        request_type: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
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

        sql = "SELECT * FROM requests"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY created_at DESC"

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
