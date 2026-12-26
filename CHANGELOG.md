# Changelog

## v2.0.1 — 2026-12-26 (P0/P1 Remediation Pass)
- **Production secret validation**: Shared `validate_production_secret()` enforces `>= 32` chars, `>= 12` unique chars, Shannon entropy `>= 3.2` bits/char, and placeholder rejection in `config.py` and `auth.py` without exposing secret values.
- **SQLite migration safety**: Refactored `init_db()` into ordered transactional `MIGRATIONS` (`apply_migrations()`) with automatic verified online backup before migrating existing non-empty databases and atomic rollback on failure. Verified on a disposable copy without altering the live DB.
- **ChromaDB metadata tooling**: Added optional `db_path` override to `vector_store.py`, logged stale-chunk cleanup warnings instead of silent pass, and added `backend/scripts/init_policy_index.py`. Verified idempotent re-indexing (7 chunks, zero duplicates, full fictional/version/hash metadata) on a disposable copy without altering the live store.
- **AI workflow edge case**: Added explicit `investigation_completed` flag to `WorkflowState` and updated `eligibility_assessment_node` to reuse account investigation state even when `customer_profile` is `None` (missing customer).
- **Rate limiting & proxy safety**: Enforced `API_RATE_LIMIT_PER_MINUTE` (single-process in-memory, excluding `/health` and `/ready`), added per-IP login burst limiting alongside per-`(IP, username)` limiting, and added `get_client_ip()` honoring `X-Forwarded-For` only from explicit `TRUSTED_PROXY_IPS`.
- **Docker build reliability**: Removed fragile `COPY chroma_db*` from `Dockerfile.backend`; container now initializes policy index safely via `init_policy_index` on startup. Placed optional PostgreSQL 16 under `profiles: ["postgres"]` in `docker-compose.yml` to accurately reflect active SQLite runtime persistence.

## v2.0.0 — 2026-12-26 (Production-Readiness Engineering Pass)

### Security & Authentication
- Added `POST /api/v1/auth/login` (bcrypt password hashing, account lockout after 5 failures, sliding-window rate limiter), `POST /api/v1/auth/refresh` (single-use SHA-256-hashed rotating refresh tokens), `POST /api/v1/auth/logout` (JTI revocation), and `GET /api/v1/auth/me`.
- Hardened JWT verification with explicit header `alg == "HS256"` / `typ == "JWT"` checks, `iat` sanity validation, and `jti` claims; production mode rejects placeholder `AUTH_SECRET_KEY`.
- Added security headers middleware (`X-Request-ID`, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, `Cache-Control: no-store` on `/auth/*`), explicit CORS allowlists, disabled `/docs` in production by default, hid internal `workflow_db` disk path in production health checks, and removed internal exception leaks on HTTP 500 responses.
- Redacted internal `lsa_review` notes, `error`, and `decided_by` from customer API responses while exposing `lsa_review`, `decided_by`, and `decided_at` to employees.
- Added precomputed dummy bcrypt hash shield for unknown usernames.

### Backend, Database & Concurrency
- Migrated SQLite persistence to tracked `schema_migrations` (v1 + v2) with new indexes, `users`, `refresh_tokens`, `revoked_tokens`, and `uploaded_documents` tables.
- Honored `WORKFLOW_DB_PATH` environment variable; added `date`/`Decimal` JSON serialization support.
- Added pagination (`limit`, `offset`, `search`, `escalated_only`) and `X-Total-Count` headers to `/requests` and `/employee/queue`.
- Eliminated N+1 notification queries in `/customers/{customer_id}/overview` via batch `get_notifications_for_requests()`.
- Converted blocking FastAPI route handlers from `async def` to `def` for threadpool-safe concurrency.
- Added thread-safe lock around CSV table cache in `csv_data_loader.py`.
- Added structured JSON logging with correlation `request_id` and secret redaction.
- Added PostgreSQL 16+ DDL (`backend/migrations/postgres/001_initial_schema.sql`), `requirements-postgres.txt`, and integrity-verified SQLite backup script (`backend/scripts/backup_db.py`).

### AI Workflow & Policy RAG
- Eliminated duplicate Policy RAG and Account Investigator invocations inside `eligibility_document_agent.py` when orchestrated by LangGraph (reducing backend test suite runtime from 49.7s to 39.4s).
- Fixed RM escalation bug where `decision="escalate"` was mistakenly treated as a terminal decision (`decision` now stays `None` on escalate).
- Fixed `submit_clarification` ordering so clarification rows and `clarification_submitted` audit events are recorded only after LangGraph resume succeeds.
- Lowered FreeLLMAPI temperature to `0.1`, added bounded retry, and added `validate_narrative_summary()` guardrail blocking decision claims.
- Added SHA-256 `content_hash`, `doc_version`, and explicit fictional-policy metadata to ChromaDB indexing, plus stale-chunk cleanup on re-index.

### Document Management
- Added `DocumentStorageProvider` abstraction with secure `LocalDiskDocumentStorage` (UUID stored filenames, path-traversal protection, magic-byte validation, extension/MIME/size checks).
- Added `/api/v1/documents/upload`, `/documents`, `/documents/{id}`, `/documents/{id}/download`, and employee-only `/documents/{id}/verify`. Uploads always begin as `pending` (never auto-verified).

### Frontends
- Upgraded both Customer Portal and Employee Workbench login flows to support bcrypt username/password sign-in while preserving the Developer Bearer Token tab.
- Customer Portal: fixed escalation banner display, added `401` session expiration handling on detail view, added secure document upload UI, added fictional policy disclosure.
- Employee Workbench: displayed Stage 1 LSA review details and `decided_by`/`decided_at`, added separation-of-duty warning, added customer document download/verification UI, added mandatory escalation notes validation, added `401` handling on detail view.

### DevOps & Documentation
- Added `Dockerfile.backend`, frontend Dockerfiles, `frontend/nginx.spa.conf`, `docker-compose.yml`, `.dockerignore`, and `.github/workflows/ci.yml`.
- Updated `.env.example` and `.gitignore` (added `chroma/`, `backend/data/backups/`, `backend/data/uploads/`).
- Added `ARCHITECTURE.md`, `SECURITY.md`, `DATABASE_DESIGN.md`, `API_DOCUMENTATION.md`, `DEPLOYMENT.md`, `LOCAL_SETUP.md`, `TESTING.md`, and `CHANGELOG.md`.

## v1.0.0 — Prior POC History (`3f75e62`, `0cc985a`)
- Completed Virtusa Jatayu Season 6 Stage 2 POC with P0 security hardening (`3f75e62`) and final decision status propagation across portals (`0cc985a`).
