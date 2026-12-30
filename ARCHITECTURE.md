# Architecture — PitchCoders Autonomous Loan Servicing

This document describes the **implemented** architecture as of v2.0.0. All policy PDFs and CSV customer records are strictly **fictional demonstration material**.

## System Overview

```mermaid
flowchart LR
    CP["Customer Portal<br/>(React + Vite, :5173)"] -->|Bearer JWT / REST| API["FastAPI Backend<br/>(:8000 /api/v1)"]
    ED["Employee Workbench<br/>(React + Vite, :3000)"] -->|Bearer JWT / REST| API
    API --> AUTH["Auth & Session Service<br/>(bcrypt, HS256 JWT, rotation, revocation)"]
    API --> DOC["Document Storage Service<br/>(Local disk adapter + magic-byte validation)"]
    API --> WF["LangGraph Orchestrator<br/>(LoanWorkflowRunner)"]
    WF --> A1["Supervisor / Intake Agent"]
    WF --> A2["Account Investigator Agent"]
    WF --> A3["Policy Agent (RAG)"]
    WF --> A4["Eligibility & Document Agent"]
    A2 --> CSV["Synthetic CSV Store<br/>(customers, loans, payments, docs)"]
    A2 --> MATH["Deterministic Decimal Math<br/>(loan_data_tool, payment_calculation_tool)"]
    A3 --> CHROMA["ChromaDB Vector Store<br/>(ONNX all-MiniLM-L6-v2, cosine)"]
    WF --> DB["SQLite WAL + SqliteSaver<br/>(requests, audit_events, checkpoints)"]
    WF -.->|Optional, non-blocking| LLM["FreeLLMAPI Local Gateway<br/>(narrative summary only)"]
```

## Mandatory Human-in-the-Loop Workflow

```mermaid
flowchart TD
    S["Customer Submits Request"] --> SUP["Supervisor Classifies Request"]
    SUP -->|Missing customer_id| CLAR["Clarification Gate (interrupt)"]
    SUP --> INV["Account Investigator<br/>(CSV + Decimal EMI)"]
    INV -->|Tool failure after 3 retries| REC["Recommendation + Escalation"]
    INV --> POL["Policy Agent (ChromaDB RAG)"]
    POL -->|no_evidence = true| REC
    POL --> ELIG["Eligibility & Document Agent<br/>(reuses state — no duplicate RAG/CSV)"]
    ELIG --> REC
    REC --> LSA["Stage 1: LSA Review Gate<br/>(complete_review / clarify / escalate)"]
    LSA -->|clarify| CLAR
    CLAR -->|resume| INV
    LSA -->|complete_review or escalate| RM["Stage 2: RM Decision Gate<br/>(approve / reject / clarify / escalate)"]
    RM -->|clarify| CLAR
    RM -->|escalate| RM
    RM -->|approve / reject<br/>(SoD enforced)| END["Terminal Status + Customer Notification"]
```

## Separation of Concerns

| Concern | Implementation | Authority |
|---|---|---|
| Verified customer & loan facts | `backend/app/tools/csv_data_loader.py` (thread-safe cache) | Read-only system of record (synthetic CSV) |
| Policy evidence | `backend/app/rag/vector_store.py` (ChromaDB + ONNX MiniLM) | Fictional demo PDFs with page-level citations |
| Financial math | `backend/app/tools/loan_data_tool.py` (`Decimal` + `ROUND_HALF_UP`) | Deterministic Python — never LLM |
| Eligibility assessment | `backend/app/agents/eligibility_document_agent.py` | Explicit `met`, `unmet`, `unknown` (`None`) |
| Optional AI narrative | `backend/app/core/llm_client.py` (`temperature=0.1` + guardrail) | Summary text only — cannot approve/reject |
| Authorization | `backend/app/workflows/loan_workflow.py` + `approval_tool.py` | Human employees only (`LSA` → different `RM`) |

## Key Engineering Guarantees

- **Zero duplicate RAG/CSV inside LangGraph**: `eligibility_assessment_node` passes pre-computed `policy_findings` and account investigation state into `assess_eligibility()`.
- **Threadpool-safe FastAPI**: All synchronous SQLite/ChromaDB/pandas/bcrypt route handlers use `def` instead of `async def` so they execute in FastAPI's worker threadpool without blocking the event loop.
- **Clarification & Escalation Semantics**: RM `escalate` sets `escalation_required=True` and leaves `decision=None`; only `approve`/`reject` populate terminal `decision`.
- **Append-only audit trail**: SQLite triggers (`prevent_audit_events_update`, `prevent_audit_events_delete`) and PostgreSQL trigger (`prevent_audit_events_mutation`) block mutation and deletion of audit rows.
- **Correlation & structured logging**: `backend/app/core/logging_config.py` emits JSON logs with `X-Request-ID` and secret redaction.

## Implemented vs Future Recommendations

- **Implemented**: SQLite WAL persistence with schema migrations v1–v3 (including `loan_payments` and `loan_rate_revisions` tables for authoritative loan progress tracking), PostgreSQL 16 DDL (`backend/migrations/postgres/001_initial_schema.sql`), bcrypt password auth, single-use refresh rotation, JTI revocation, secure local document storage with magic-byte checks, read-time PDF citation mojibake normalization, Docker/Compose/CI configs (Docker/PostgreSQL runtime not verified in this local environment).
- **Optional LLM gateway**: FreeLLMAPI narrative summary integration is optional and currently unavailable/disabled (`ENABLE_LLM_SUMMARY=false`); deterministic workflow recommendations and fallback summaries operate without it.
- **Future recommendations**: Runtime PostgreSQL SQLAlchemy/psycopg repository adapter (replacing SQLite driver when `DATABASE_URL` is set), Redis-backed distributed rate limiter, Azure Blob/S3 document storage adapter, enterprise OIDC/Entra ID integration via the `IdentityProvider` protocol.
