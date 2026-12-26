# Security Architecture & Controls

This document details **verified, implemented** security controls and remaining production deployment limitations.

## Implemented Controls

### 1. Authentication & Session Management
- **Password hashing**: `bcrypt` with per-password random salt (`rounds=12`) via `backend/app/core/auth_service.py`. Plaintext passwords are never stored.
- **Constant-time verification**: Precomputed dummy bcrypt hash shield for unknown usernames to reduce timing enumeration.
- **JWT signing & validation** (`backend/app/core/auth.py`):
  - HMAC-SHA256 (`HS256`) verified with `hmac.compare_digest`.
  - Explicit header checks (`alg == "HS256"`, `typ == "JWT"`) blocking `alg: none` forgery.
  - Mandatory `exp`, `sub`, `role`, `env`, and `customer_id` (for customers); `iat` future-timestamp validation.
  - Production environment rejects development tokens, missing/placeholder `AUTH_SECRET_KEY`, secrets shorter than 32 characters, fewer than 12 unique characters, or Shannon entropy below 3.2 bits/char (`validate_production_secret()`). Secret values are never included in error messages.
- **Refresh token rotation**: Cryptographically random refresh tokens stored only as SHA-256 hashes in `refresh_tokens`; single-use consumption invalidates the old token on rotation.
- **Logout & revocation**: `POST /api/v1/auth/logout` records the active access token `jti` in `revoked_tokens` and revokes the refresh token.
- **Rate limiting & lockout (single-process in-memory)**:
  - Global per-IP API rate limiter (`API_RATE_LIMIT_PER_MINUTE`, default `300/min`, excluding `/health` and `/ready`; returns `429` with `Retry-After: 60`).
  - Dual login rate limiter: per-IP burst cap (`LOGIN_RATE_LIMIT_IP_MAX_ATTEMPTS`) plus per-`(IP, username)` cap (`LOGIN_RATE_LIMIT_MAX_ATTEMPTS`) within `LOGIN_RATE_LIMIT_WINDOW_SECONDS`.
  - Proxy-safe IP resolution (`get_client_ip()`): ignores `X-Forwarded-For` unless the peer IP is explicitly listed in `TRUSTED_PROXY_IPS`.
  - Account lockout after 5 consecutive failed logins (`423 Locked` for 5 minutes).
  - *Not distributed:* For multi-replica deployments, replace with Redis or API gateway rate limiting.
- **Demo account guard**: Local demo accounts are seeded **only** when `APP_ENV != production`. Developer token CLI refuses to run when `APP_ENV=production`.

### 2. Authorization, RBAC & Separation of Duty
- Server-side FastAPI dependencies (`get_current_user`, `require_roles`, `enforce_customer_ownership`) enforce all permissions.
- **Customers**: Isolated to their own `customer_id` across requests, loans, overviews, notifications, clarifications, and documents. Internal `lsa_review` notes, `error` fields, and employee `decided_by` IDs are redacted from customer API responses.
- **Loan Servicing Agent (`loan_servicing_agent`)**: Cannot approve or reject (`403`).
- **Relationship Manager (`relationship_manager`)**: Cannot bypass mandatory Stage 1 LSA review (`409`). Cannot issue final approval/rejection on a case where the same `actor_id` performed the LSA review (`403` separation of duty).
- **Audit trail**: Restricted strictly to `loan_servicing_agent` and `relationship_manager`.

### 3. Input Validation & Injection Protection
- Strict Pydantic `ConfigDict(extra="forbid")` allowlists on `LoanRequestContext`, `ClarificationResponsePayload`, auth payloads, and document uploads (blocks test-fixture injection such as `supplied_loan_data`).
- Parameterized SQL queries across `persistence.py` (no string interpolation of user inputs into SQL values).
- React JSX auto-escaping; zero `dangerouslySetInnerHTML`, `innerHTML`, or `eval()` in either frontend.

### 4. Secure Document Upload & Storage
- Allowlisted extensions (`.pdf`, `.png`, `.jpg`, `.jpeg`) and matching MIME types.
- **Magic-byte signature verification** (`%PDF-`, PNG header, JPEG header) blocks disguised HTML/scripts/executables.
- Size limits enforced before base64 decoding (`413`) and after decoding (`400`); empty files rejected.
- Filename sanitization strips path traversal; server stores files under random UUID filenames with `Path.relative_to()` boundary checks.
- Downloads return `Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`, and `Cache-Control: no-store`.
- Uploaded documents **always** begin with `verification_status="pending"` — never auto-verified.

### 5. HTTP Security Headers & Operational Hardening
- `X-Request-ID` correlation ID, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`.
- `Cache-Control: no-store` on `/api/v1/auth/*`.
- Explicit CORS methods & headers (no `*` with credentials).
- `/docs`, `/redoc`, and `/openapi.json` disabled by default when `APP_ENV=production` (override via `DOCS_ENABLED=true`).
- `/health` and `/ready` hide internal `workflow_db` filesystem path when `APP_ENV=production`.
- Unhandled `500` errors return generic messages without stack traces.
- Structured JSON logs redact `Bearer ...`, `AUTH_SECRET_KEY=...`, and `password=...`.

### 6. AI Safety Guardrails
- `validate_narrative_summary()` blocks LLM text that claims approval/rejection authority.
- Missing evidence/policy failures escalate safely to humans (`cannot_determine`), never auto-approve.

## Remaining Production Security Limitations (Pending External Infra)

1. **In-memory rate limiter**: `SlidingWindowRateLimiter` is per-process. Multi-replica deployments require Redis or API gateway rate limiting.
2. **HTTPS/TLS termination**: Must be configured at reverse proxy / cloud ingress (ALB, Nginx, Azure Container Apps).
3. **Enterprise IdP / MFA**: Local bcrypt login is provided; integrate Microsoft Entra ID / OIDC / SAML via the `IdentityProvider` protocol boundary for enterprise SSO and MFA.
4. **Malware scanning**: Magic-byte validation stops extension spoofing, but production deployments handling untrusted uploads should add async ClamAV or cloud AV scanning.
5. **Secrets management**: Use Azure Key Vault / AWS Secrets Manager / Vault in production instead of `.env` files.
6. **PostgreSQL runtime adapter**: SQLite is still the active runtime driver; switch to PostgreSQL for multi-node HA deployments.
7. **Fictional policy disclosure**: All 5 policy PDFs are fictional demonstration assets and must not be represented as real banking compliance rules.
