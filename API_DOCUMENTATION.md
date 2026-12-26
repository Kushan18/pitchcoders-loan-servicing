# API Documentation (`/api/v1`)

Interactive OpenAPI/Swagger UI is available at `http://127.0.0.1:8000/docs` when `APP_ENV != production` (or `DOCS_ENABLED=true`).

All protected endpoints require `Authorization: Bearer <access_token>`.

## Authentication & Sessions

| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/auth/login` | Public (rate-limited) | Authenticate username/password (bcrypt). Returns `access_token`, `refresh_token`, `expires_in`, and `user`. Lockout returns `423`; rate limit returns `429`. |
| `POST` | `/auth/refresh` | Public | Single-use refresh token rotation. Returns new `access_token` + `refresh_token`. Reusing old token returns `401`. |
| `POST` | `/auth/logout` | Any role | Revokes active access token `jti` and optional `refresh_token`. |
| `GET` | `/auth/me` | Any role | Returns authenticated user profile. |

## Loan Servicing Workflows

| Method | Path | Role | Description |
|---|---|---|---|
| `POST` | `/requests` | Any (customers bound to own `customer_id`) | Submit one of the 5 official request types (`payment_change`, `payment_deferral`, `payment_date_change`, `loan_modification`, `documents_needed`). Supports `Idempotency-Key`. Strict allowlisted `context`. |
| `GET` | `/requests` | Any (customers see own only) | List requests. Supports `status`, `customer_id`, `review_stage`, `request_type`, `escalated_only`, `search`, `limit`, `offset`. Returns `X-Total-Count` header. |
| `GET` | `/requests/{request_id}` | Owner or Employee | Request state, investigation findings, policy citations, calculations, explainability. Customers have `lsa_review`, `error`, and `decided_by` redacted. |
| `POST` | `/requests/{request_id}/clarify` | Customer owner | Submit allowlisted clarification response (`customer_response`, `loan_id`, `requested_new_date`, `request_date`) and resume LangGraph workflow. Supports `expected_version`. |
| `GET` | `/requests/{request_id}/notifications` | Owner or Employee | Persisted customer status notifications. |
| `GET` | `/employee/queue` | LSA or RM | Pending employee review queue. Supports `include_awaiting_info`, `request_type`, `escalated_only`, `search`, `limit`, `offset`, `X-Total-Count`. |
| `POST` | `/requests/{request_id}/review` | `loan_servicing_agent` | Stage 1 mandatory review (`complete_review`, `clarify`, `escalate`). Supports `expected_version`. |
| `POST` | `/requests/{request_id}/decision` | `relationship_manager` | Stage 2 final decision (`approve`, `reject`, `clarify`, `escalate`). Reject/escalate require non-empty `feedback`. Requires completed Stage 1 LSA review by a **different** employee (`409` / `403`). |
| `GET` | `/requests/{request_id}/audit` | LSA or RM | Immutable append-only audit trail. |
| `GET` | `/customers/{customer_id}/overview` | Owner or Employee | Profile, loans with deterministic EMI, payments, CSV doc summary, uploaded documents, requests, and batch-loaded notifications. |

## Secure Document Management

| Method | Path | Role | Description |
|---|---|---|---|
| `POST` | `/documents/upload` | Owner or Employee | JSON base64 upload with strict extension, MIME, magic-byte, and size validation (`413` / `400`). Always created with `verification_status="pending"`. |
| `GET` | `/documents` | Owner or Employee | List uploaded documents (`customer_id`, `loan_id`, `request_id`, `verification_status`). |
| `GET` | `/documents/{document_id}` | Owner or Employee | Public document metadata (no server paths or storage keys). |
| `GET` | `/documents/{document_id}/download` | Owner or Employee | Secure binary download with `Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`. |
| `POST` | `/documents/{document_id}/verify` | LSA or RM | Mark uploaded document `verified`, `rejected` (notes required), or `expired`. Appends audit event when linked to `request_id`. |

## Health & Readiness

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/health` | Public | Dependency status (`sqlite_ready`, `schema_version`, `rag_ready`, `rag_chunks`, `csv_ready`). Hides `workflow_db` path in production. |
| `GET` | `/ready` | Public | Returns `200` only when SQLite and ChromaDB are both ready; otherwise `503`. |
