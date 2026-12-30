# Database Design & Migration Strategy

## Current Runtime Store (SQLite WAL — Schema Version 3)

- Default path: `backend/data/workflow/loan_servicing.db` (configurable via `WORKFLOW_DB_PATH`).
- Concurrency settings: `PRAGMA journal_mode=WAL`, `PRAGMA busy_timeout=10000`, `PRAGMA synchronous=NORMAL`, `PRAGMA foreign_keys=ON`.
- LangGraph checkpointer: official `langgraph-checkpoint-sqlite` (`SqliteSaver`) sharing the same DB (`checkpoints`, `writes` tables).
- Schema migration tracking: `schema_migrations` table records applied versions (`1`, `2`, `3`). `apply_migrations()` runs pending migrations in ascending order inside explicit `BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK` transactions and automatically creates an integrity-verified online backup in `<db_dir>/pre_migration_backups/` before modifying an existing non-empty database.
- **Live DB status (verified 2026-12-27, read-only):** `backend/data/workflow/loan_servicing.db` is at schema version `3` (`001_initial_workflow_schema`, `002_auth_sessions_and_document_uploads`, `003_loan_payments_and_rate_revisions`) with `PRAGMA integrity_check = ok` and zero foreign-key violations.

## Core Tables

| Table | Purpose | Key Constraints / Indexes |
|---|---|---|
| `schema_migrations` | Applied migration versions | `version` PK |
| `requests` | Servicing request metadata, optimistic `version`, serialized `state_json` | Indexes on `customer_id`, `status`, `review_stage`, `request_type`, `created_at DESC`, `escalation_required` |
| `audit_events` | Immutable append-only audit log | FK → `requests`; `UNIQUE(request_id, sequence_no)`; unique partial index `(request_id, idempotency_key)`; UPDATE/DELETE abort triggers |
| `clarifications` | Customer clarification prompts & responses | FK → `requests`; index `(request_id, status)` |
| `notifications` | Persisted customer status notifications | FK → `requests`; indexes `(request_id, created_at)`, `(customer_id, created_at DESC)` |
| `idempotency_keys` | Deduplication of `POST /requests` by `Idempotency-Key` + SHA-256 payload hash | FK → `requests` |
| `users` | Auth accounts with `bcrypt` `password_hash`, lockout counters, `is_demo_account` | `username` UNIQUE; indexes on `role`, `customer_id` |
| `refresh_tokens` | SHA-256 hashed single-use rotating refresh tokens | `jti` UNIQUE; index on `actor_id` |
| `revoked_tokens` | Revoked access-token JTIs for logout invalidation | Index on `expires_at` |
| `uploaded_documents` | Metadata for securely uploaded customer documents (`verification_status` defaults to `'pending'`) | Indexes on `customer_id`, `loan_id`, `request_id`, `verification_status` |
| `loan_payments` | Recorded loan payment ledger rows merged with CSV history (schema v3) | Indexes on `loan_id`, `customer_id` |
| `loan_rate_revisions` | Verified interest rate revision records (schema v3) | Index on `loan_id` |

## Synthetic Banking CSV Datasets (`backend/data/csv/`)

Read-only fictional banking records loaded with thread-safe mtime caching in `backend/app/tools/csv_data_loader.py`:
- `customers.csv` (28 rows)
- `loans.csv` (30 rows; `CUST-028` intentionally has 0 loans)
- `payment_history.csv` (116 rows; `LOAN-030` intentionally has 0 rows)
- `document_submissions.csv` (123 rows across 9 policy categories)

## PostgreSQL 16+ Production Schema

A normalized, production-ready PostgreSQL DDL mirroring schema v2 (using `JSONB`, `TIMESTAMPTZ`, `CHECK` constraints, partial indexes, and PL/pgSQL append-only trigger) is provided in:

- [001_initial_schema.sql](./backend/migrations/postgres/001_initial_schema.sql)
- Optional driver dependencies: [requirements-postgres.txt](./requirements-postgres.txt)

> Note: Runtime execution currently uses SQLite (`WorkflowStore`) and PostgreSQL deployment has **not** been verified in this local environment. Switching the live application runtime to PostgreSQL requires wiring a SQLAlchemy/`psycopg` implementation of `WorkflowStore` + `langgraph-checkpoint-postgres` behind `DATABASE_URL`.

## Backup, Verification & Rollback Strategy

Create an integrity-verified SQLite backup using SQLite's online backup API (safe even while WAL is active):

```powershell
.\.venv\Scripts\python.exe -m backend.scripts.backup_db
```

Backups are stored in `backend/data/backups/` (gitignored) and validated automatically with `PRAGMA integrity_check;`.

**Rollback procedure**:
1. Stop the FastAPI backend process.
2. Preserve the current DB file by renaming it with a timestamp suffix.
3. Restore the verified backup file from `backend/data/backups/` to `backend/data/workflow/loan_servicing.db`.
4. Remove stale `-wal`/`-shm` sidecar files if present for the replaced DB.
5. Restart FastAPI and verify `GET /api/v1/ready`.
