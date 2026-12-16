# PitchCoders — Autonomous Loan Servicing System (Virtusa Jatayu Season 6 Stage 2 POC)

**Theme:** Forward Deployed Engineering – Autonomous Loan Servicing (Use Case 1)

An agentic AI loan servicing proof of concept combining deterministic Python financial calculations, persistent ChromaDB Policy RAG, synthetic banking CSV records, LangGraph state orchestration, human-in-the-loop (LSA -> RM) approval gates, and unified fintech React applications for customers and employees.

---

## 1. Architecture Overview

- **Four Specialized AI Agents** (coordinated by **LangGraph**, not a 5th agent):
  1. **Supervisor / Intake Agent** (`backend/app/agents/supervisor.py`): Validates request types, identifies missing inputs, initializes and transitions `WorkflowState`.
  2. **Account Investigator Agent** (`backend/app/agents/account_investigator.py`): Queries synthetic banking CSVs (`customers.csv`, `loans.csv`, `payment_history.csv`, `document_submissions.csv`) with strict customer-to-loan ownership isolation and delegates math to deterministic Python calculation tools.
  3. **Policy Agent** (`backend/app/agents/policy_agent.py`): Queries persistent ChromaDB (`./chroma_db`, collection `policy_chunks`, cosine metric, cached ONNX `all-MiniLM-L6-v2` embeddings) and returns exact filenames, pages, passages, and retrieval distances—triggering `no_evidence=True` escalation when policy evidence is absent.
  4. **Eligibility & Document Agent** (`backend/app/agents/eligibility_document_agent.py`): Evaluates documented policy conditions with explicit `met`, `unmet`, and `unknown` (`None`) buckets, cross-checks submitted documents against the 9 policy categories in `required_documents_policy.pdf`, and never auto-approves or auto-rejects requests.
- **Persistent Workflow & Audit Layer** (`backend/app/workflows/persistence.py` & `loan_workflow.py`):
  - SQLite workflow store + official `langgraph-checkpoint-sqlite` (`SqliteSaver`) checkpointer for pause/resume across restarts.
  - Optimistic concurrency control (`version` CAS checks), `Idempotency-Key` deduplication, append-only `audit_events`, persisted `notifications`, and `clarification_requests`.
  - **Human-in-the-Loop Governance**: Mandatory **Loan Servicing Agent (`loan_servicing_agent`)** review first -> **Relationship Manager (`relationship_manager`)** final `approve` / `reject` / `clarify` / `escalate` decision second. AI never issues final human decisions.

---

## 2. Five Official Customer Request Workflows

| Request Type | Customer Question | Evaluation Source |
|---|---|---|
| `payment_change` | Why did my loan payment change? | Payment history comparison (`payment_history.csv`), deterministic EMI validation, and `payment_change_explanations.pdf` |
| `payment_deferral` | Can I defer my next payment? | Consecutive/total deferrals, continuous payment history (`loans.csv`), and `deferral_policy.pdf` |
| `payment_date_change` | Can I change my payment date? | Frequency (`>= 6` months), 15-day due-date gap, max total changes, and `payment_date_change_policy.pdf` |
| `loan_modification` | Am I eligible for a loan modification? | Loan age (`>= 12` mo), on-time EMIs (`>= 12`), DTI (`<= 50%`), payment extensions (`<= 2`), and `loan_modification_policy.pdf` |
| `documents_needed` | What documents do I need to submit? | 9 document categories, 6-month expiry validation, CSV verification lookup, and `required_documents_policy.pdf` |

---

## 3. Synthetic Banking CSV Datasets (`backend/data/csv/`)

All data is strictly fictional and internally consistent (`CUST-001`..`CUST-028`):

1. `customers.csv` (28 rows): `customer_id`, `full_name`, `email`, `phone`, `employment_type`, `annual_income`, `city`, `created_date`
2. `loans.csv` (30 rows; `CUST-028` intentionally has 0 loans): `loan_id`, `customer_id`, `loan_type`, `principal`, `annual_rate`, `term_months`, `stated_emi`, `age_months`, `on_time_emi_count`, `dti_ratio`, `payment_extensions_last_12m`, `has_continuous_payment_history`, `consecutive_deferred`, `total_deferrals`, `last_payment_date_change_monthsago`, `original_due_date`, `total_payment_date_changes`, `is_secured`, `status`
3. `payment_history.csv` (116 rows across `LOAN-001`..`LOAN-029`; `LOAN-030` has 0 payment history rows): `payment_id`, `loan_id`, `customer_id`, `period_number`, `due_date`, `paid_date`, `emi_amount`, `amount_paid`, `on_time`, `payment_change_reason`, `payment_change_evidence`
4. `document_submissions.csv` (123 rows across all 9 policy categories with `verified`, `pending`, `rejected`, `expired` statuses): `document_id`, `customer_id`, `loan_id`, `document_category`, `submission_date`, `expiry_date`, `verification_status`

---

## 4. Environment & Security Configuration

- Never commit `.env`, `.venv/`, `node_modules/`, `dist/`, runtime `.db*` files, or secrets.
- Configure `AUTH_SECRET_KEY` in `.env` (or `$env:AUTH_SECRET_KEY` in PowerShell) so FastAPI and the developer token CLI sign and verify Bearer tokens with the same HMAC-SHA256 secret across terminals.
- `APP_ENV=production` disables the developer token CLI and requires explicit `AUTH_SECRET_KEY`.
- Optional narrative summaries use FreeLLMAPI (`FREELLMAPI_BASE_URL=http://127.0.0.1:31415`). Deterministic workflow steps, financial math, Policy RAG, and human approvals continue safely even when the local LLM gateway is offline.

---

## 5. Local Startup Instructions (Windows PowerShell)

### Backend API (`http://127.0.0.1:8000`)

```powershell
# Activate or use the project virtual environment directly
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

- Health check: `http://127.0.0.1:8000/api/v1/health`
- Readiness probe (SQLite + ChromaDB + CSV validation): `http://127.0.0.1:8000/api/v1/ready`
- Swagger UI: `http://127.0.0.1:8000/docs`

### Generate Local Demo Bearer Tokens

```powershell
# Customer token (bound to customer_id)
.\.venv\Scripts\python.exe -m backend.app.core.auth --role customer --actor-id cust-user-1 --customer-id CUST-001

# Loan Servicing Agent token (Stage 1 mandatory review)
.\.venv\Scripts\python.exe -m backend.app.core.auth --role loan_servicing_agent --actor-id lsa-employee-1

# Relationship Manager token (Stage 2 final approve/reject)
.\.venv\Scripts\python.exe -m backend.app.core.auth --role relationship_manager --actor-id rm-manager-1
```

### React Customer Portal (`http://localhost:5173`)

```powershell
cd frontend/customer-portal
npm install
npm run dev
```

### React Employee Dashboard (`http://localhost:3000`)

```powershell
cd frontend/employee-dashboard
npm install
npm run dev
```

---

## 6. Key API Endpoints (`/api/v1`)

- `GET /health`, `GET /ready`
- `GET /customers/{customer_id}/overview` (customer-owned overview, loans, payments, docs, requests, notifications)
- `POST /requests` (supports `Idempotency-Key`), `GET /requests`, `GET /requests/{request_id}`
- `POST /requests/{request_id}/clarify`, `GET /requests/{request_id}/notifications`
- `GET /employee/queue`, `POST /requests/{request_id}/review` (LSA), `POST /requests/{request_id}/decision` (RM), `GET /requests/{request_id}/audit`

---

## 7. Running Tests & Verification

```powershell
# Full backend & E2E unittest suite
.\.venv\Scripts\python.exe -m unittest `
  backend.tests.test_csv_validation `
  backend.tests.test_csv_integration `
  backend.tests.test_e2e_workflows `
  backend.tests.test_subgroup4a_persistence `
  backend.tests.test_subgroup4b_workflow `
  backend.tests.test_subgroup4c_api_auth `
  backend.tests.test_final_verification -v

# Individual agent checks
.\.venv\Scripts\python.exe -m backend.app.agents.supervisor
.\.venv\Scripts\python.exe -m backend.app.agents.account_investigator
.\.venv\Scripts\python.exe -m backend.app.agents.policy_agent
.\.venv\Scripts\python.exe -m backend.app.agents.eligibility_document_agent

# Frontend unit tests & production builds
cd frontend/customer-portal; npm test; npm run build
cd ../employee-dashboard; npm test; npm run build
```
