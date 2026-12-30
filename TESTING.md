# Testing & Verification Report

Latest verified results recorded on 2026-12-27 in the local Windows environment (Python `3.11`, Node.js `22+`, SQLite schema version `3`).

## Executed Test Summary (77/77 Automated Tests Passed)

| Suite | Command | Result | Duration |
|---|---|---|---|
| Backend & Production-Readiness (10 modules) | `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` | **59 passed, 0 failed, 0 skipped** | `130.738s` |
| Customer Portal unit tests | `npm --prefix frontend/customer-portal test` | **9 passed, 0 failed, 0 skipped** | `1.37s` |
| Customer Portal production build | `npm --prefix frontend/customer-portal run build` | **Built** (`index-209RU1Gh.js` `215.20 kB`, `index-BoMWrAtp.css` `33.22 kB`) | `4.46s` |
| Employee Workbench unit tests | `npm --prefix frontend/employee-dashboard test` | **9 passed, 0 failed, 0 skipped** | `647.07ms` |
| Employee Workbench production build | `npm --prefix frontend/employee-dashboard run build` | **Built** (`index-DuMSiUV1.js` `199.43 kB`, `index-BGK7eiKc.css` `26.87 kB`) | `3.46s` |

## Backend Test Modules Covered (10 modules, 59 tests)

1. `backend.tests.test_csv_validation` (3 tests) — schema, primary key, FK, ownership isolation.
2. `backend.tests.test_csv_integration` (4 tests) — overview endpoint, all 5 CSV workflows, doc tools, deterministic math.
3. `backend.tests.test_e2e_workflows` (3 tests) — complete E2E flows across all 5 request types with clarification and HITL approval.
4. `backend.tests.test_subgroup4a_persistence` (8 tests) — append-only triggers, CAS conflicts, multiprocessing concurrency, idempotency, `SqliteSaver`, separation of duty.
5. `backend.tests.test_subgroup4b_workflow` (6 tests) — checkpoint recovery, clarification pause/resume, missing policy escalation, retry backoff, fixture-injection blocking.
6. `backend.tests.test_subgroup4c_api_auth` (5 tests) — expiry, tamper, production rejection of dev tokens, ownership, RBAC, P0 security checks.
7. `backend.tests.test_final_verification` (5 tests) — CLI production block, `/health`/`/ready`/CORS/DB outage, explainability, exponential backoff, LLM fallback, PDF text normalization.
8. `backend.tests.test_production_readiness` (11 tests) — schema v3 migration & backup script, bcrypt login/refresh rotation/logout/lockout, JWT alg & secret validation, secure document upload/download/verification, security headers/redaction/escalation/pagination, LLM guardrail, single RAG invocation.
9. `backend.tests.test_loan_balance_service` (9 tests) — authoritative loan balance ledger, CSV + DB payment merging, rate revision handling, `incomplete_rate_history` safety (no invented balances).
10. `backend.tests.test_policy_citation_normalization` (5 tests) — clean text, legacy mojibake repair (`–`, `≥`, `≤`), idempotence, non-mutation of original state dicts, empty/`None` safety.

## Live Verification Snapshot (2026-12-27)

- **Backend**: Restarted cleanly from `.venv` on `http://127.0.0.1:8000`; `GET /api/v1/health` → `200 ok`, `GET /api/v1/ready` → `200 ready`.
- **SQLite integrity (read-only)**: Schema version `3`, `PRAGMA integrity_check = ok`, `PRAGMA foreign_key_check = []`; historical `requests` and `audit_events` SHA-256 digests unchanged.
- **ChromaDB (`policy_chunks`)**: `7` chunks verified with `doc_version="demo-v1"`, `content_hash`, `is_fictional_demo=True`, `source_type="fictional_demo_policy"`; retrieval returns clean hits (`no_evidence: False`). Backup verified at `backend/data/backups/chroma_db_backup_20261227`.
- **Live citation normalization**: `0` mojibake hits across live API responses and Employee Dashboard UI (`–`, `≥`, `≤` render cleanly) while raw SQLite rows remain untouched.
- **Auth & RBAC**: Customer (`cust001`), LSA (`lsa01`), and RM (`rm01`) logins succeed; cross-customer (`403`), customer→employee (`403`), LSA→decision (`403`), RM→review (`403`), RM bypass LSA (`409`), and empty reject feedback (`400`) all enforced.
- **Production bundle scan**: `0` matches for `DemoCustomer@2026`, `DemoEmployee@2026`, or `Demo Accounts` in either `dist/` bundle.

## Items Not Verified Locally

- Docker image builds and `docker compose up` (Docker daemon unavailable in local environment).
- Live PostgreSQL 16 runtime adapter (DDL provided in `backend/migrations/postgres/001_initial_schema.sql`; active runtime uses SQLite WAL).
- Optional FreeLLMAPI narrative summary gateway (currently unavailable/disabled; deterministic fallback works).
- External enterprise IdP (Entra ID / OIDC) and cloud object storage (Azure Blob / S3).
