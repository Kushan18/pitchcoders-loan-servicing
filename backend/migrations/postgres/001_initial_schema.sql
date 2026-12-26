-- PostgreSQL 16+ production schema for PitchCoders – Autonomous Loan Servicing
-- Compatible with backend/app/workflows/persistence.py SQLite v2 schema.
-- Apply with: psql "$DATABASE_URL" -f backend/migrations/postgres/001_initial_schema.sql

BEGIN;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS requests (
    request_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL,
    loan_id TEXT,
    request_type TEXT NOT NULL CHECK (
        request_type IN ('payment_change', 'payment_deferral', 'payment_date_change', 'loan_modification', 'documents_needed')
    ),
    status TEXT NOT NULL CHECK (
        status IN ('submitted', 'under_investigation', 'awaiting_info', 'awaiting_approval', 'approved', 'rejected', 'resolved')
    ),
    review_stage TEXT NOT NULL DEFAULT 'not_started',
    lsa_review_completed BOOLEAN NOT NULL DEFAULT FALSE,
    escalation_required BOOLEAN NOT NULL DEFAULT FALSE,
    version INTEGER NOT NULL DEFAULT 1,
    state_json JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_requests_customer ON requests(customer_id);
CREATE INDEX IF NOT EXISTS idx_requests_status ON requests(status);
CREATE INDEX IF NOT EXISTS idx_requests_review_stage ON requests(review_stage);
CREATE INDEX IF NOT EXISTS idx_requests_type ON requests(request_type);
CREATE INDEX IF NOT EXISTS idx_requests_created_at ON requests(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_requests_escalation ON requests(escalation_required) WHERE escalation_required = TRUE;

CREATE TABLE IF NOT EXISTS audit_events (
    event_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL REFERENCES requests(request_id),
    sequence_no INTEGER NOT NULL,
    timestamp TIMESTAMPTZ NOT NULL,
    event_type TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    actor_role TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT,
    idempotency_key TEXT,
    summary TEXT NOT NULL,
    payload_json JSONB NOT NULL,
    UNIQUE(request_id, sequence_no)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_audit_req_idem
    ON audit_events(request_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_audit_actor ON audit_events(actor_id, timestamp DESC);

CREATE OR REPLACE FUNCTION prevent_audit_events_mutation()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'audit_events are append-only and cannot be modified or deleted';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_prevent_audit_events_update ON audit_events;
CREATE TRIGGER trg_prevent_audit_events_update
    BEFORE UPDATE ON audit_events
    FOR EACH ROW EXECUTE FUNCTION prevent_audit_events_mutation();

DROP TRIGGER IF EXISTS trg_prevent_audit_events_delete ON audit_events;
CREATE TRIGGER trg_prevent_audit_events_delete
    BEFORE DELETE ON audit_events
    FOR EACH ROW EXECUTE FUNCTION prevent_audit_events_mutation();

CREATE TABLE IF NOT EXISTS clarifications (
    clarification_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL REFERENCES requests(request_id),
    requested_by TEXT NOT NULL,
    requested_role TEXT NOT NULL,
    prompt TEXT NOT NULL,
    missing_fields_json JSONB NOT NULL,
    response_json JSONB,
    status TEXT NOT NULL CHECK (status IN ('pending', 'answered')),
    created_at TIMESTAMPTZ NOT NULL,
    answered_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_clarifications_req_status ON clarifications(request_id, status);

CREATE TABLE IF NOT EXISTS notifications (
    notification_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL REFERENCES requests(request_id),
    customer_id TEXT NOT NULL,
    status_at_notification TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    read_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_notifications_request ON notifications(request_id, created_at ASC);
CREATE INDEX IF NOT EXISTS idx_notifications_customer ON notifications(customer_id, created_at DESC);

CREATE TABLE IF NOT EXISTS idempotency_keys (
    idempotency_key TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL,
    request_type TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    request_id TEXT NOT NULL REFERENCES requests(request_id),
    created_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('customer', 'loan_servicing_agent', 'relationship_manager')),
    customer_id TEXT,
    display_name TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    is_demo_account BOOLEAN NOT NULL DEFAULT FALSE,
    failed_login_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_users_role ON users(role);
CREATE INDEX IF NOT EXISTS idx_users_customer_id ON users(customer_id);

CREATE TABLE IF NOT EXISTS revoked_tokens (
    jti TEXT PRIMARY KEY,
    actor_id TEXT NOT NULL,
    expires_at BIGINT NOT NULL,
    revoked_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_revoked_tokens_exp ON revoked_tokens(expires_at);

CREATE TABLE IF NOT EXISTS refresh_tokens (
    token_hash TEXT PRIMARY KEY,
    jti TEXT NOT NULL UNIQUE,
    actor_id TEXT NOT NULL,
    role TEXT NOT NULL,
    customer_id TEXT,
    env TEXT NOT NULL,
    expires_at BIGINT NOT NULL,
    revoked BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_refresh_tokens_actor ON refresh_tokens(actor_id);

CREATE TABLE IF NOT EXISTS uploaded_documents (
    document_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL,
    loan_id TEXT,
    request_id TEXT REFERENCES requests(request_id),
    document_category TEXT NOT NULL,
    original_filename TEXT NOT NULL,
    stored_filename TEXT NOT NULL,
    storage_provider TEXT NOT NULL DEFAULT 'local',
    storage_key TEXT NOT NULL,
    content_type TEXT NOT NULL,
    file_size_bytes BIGINT NOT NULL,
    sha256_hash TEXT NOT NULL,
    verification_status TEXT NOT NULL DEFAULT 'pending' CHECK (
        verification_status IN ('pending', 'verified', 'rejected', 'expired')
    ),
    uploaded_by TEXT NOT NULL,
    uploaded_role TEXT NOT NULL,
    verified_by TEXT,
    verified_at TIMESTAMPTZ,
    verification_notes TEXT,
    expiry_date DATE,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_uploaded_docs_customer ON uploaded_documents(customer_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_uploaded_docs_loan ON uploaded_documents(loan_id);
CREATE INDEX IF NOT EXISTS idx_uploaded_docs_request ON uploaded_documents(request_id);
CREATE INDEX IF NOT EXISTS idx_uploaded_docs_status ON uploaded_documents(verification_status);

INSERT INTO schema_migrations (version, name) VALUES
    (1, '001_initial_workflow_schema'),
    (2, '002_auth_sessions_and_document_uploads')
ON CONFLICT (version) DO NOTHING;

COMMIT;
