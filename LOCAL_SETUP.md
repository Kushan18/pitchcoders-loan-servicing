# Local Setup Guide (Windows PowerShell)

Docker is **not required** for ordinary local development. Run the commands below from the repository root.

## Prerequisites

- Python 3.11 (virtual environment at `.venv\`)
- Node.js 22+ and npm

## 1. Environment Configuration

Copy `.env.example` to `.env` if `.env` does not already exist (never overwrite an existing `.env` or commit it):

```powershell
# Generate a strong local development secret if needed
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
```

Key settings:
- `APP_ENV=development`
- `AUTH_SECRET_KEY=<same secret used by backend and CLI>`
- `CHROMA_DB_PATH=./chroma_db`
- `WORKFLOW_DB_PATH=backend/data/workflow/loan_servicing.db`
- `DOCUMENT_STORAGE_DIR=backend/data/uploads`
- `ENABLE_LLM_SUMMARY=false` (optional FreeLLMAPI gateway at `http://127.0.0.1:31415`; currently unavailable/disabled, deterministic fallback summaries work without it)

## 2. Start Backend API (`http://127.0.0.1:8000`)

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Verify readiness:
- Health: `http://127.0.0.1:8000/api/v1/health`
- Ready: `http://127.0.0.1:8000/api/v1/ready`
- Swagger UI: `http://127.0.0.1:8000/docs`

## 3. Start Customer Portal (`http://localhost:5173`)

`frontend/customer-portal/.env.development` sets `VITE_DEMO_MODE=true` for `npm run dev`. In development mode only (`import.meta.env.DEV && import.meta.env.VITE_DEMO_MODE === "true"`), clicking **Use** inside **Demo Accounts** autofills both the demo username and password. Production builds (`npm run build`) ignore `.env.development` and strip the Demo Accounts UI and demo credentials completely. Override with `$env:VITE_DEMO_MODE="false"` to hide it in dev.

```powershell
cd frontend/customer-portal
npm install
npm run dev
```

## 4. Start Employee Workbench (`http://localhost:3000`)

`frontend/employee-dashboard/.env.development` sets `VITE_DEMO_MODE=true` for `npm run dev`. In development mode only (`import.meta.env.DEV && import.meta.env.VITE_DEMO_MODE === "true"`), clicking **Use** inside **Demo Accounts** autofills both the demo username and password. Production builds (`npm run build`) ignore `.env.development` and strip the Demo Accounts UI and demo credentials completely. Override with `$env:VITE_DEMO_MODE="false"` to hide it in dev.

```powershell
cd frontend/employee-dashboard
npm install
npm run dev
```

## 5. Sign In (Two Supported Local Modes)

### Option A — Username & Password (bcrypt, seeded automatically in non-production)

Default development demo accounts (overridable via `DEMO_CUSTOMER_PASSWORD` / `DEMO_EMPLOYEE_PASSWORD`; **never seeded in production**):

| Portal | Username | Role / Scope | Default Local Dev Password |
|---|---|---|---|
| Customer Portal | `cust001` | `customer` (`CUST-001`) | `DemoCustomer@2026` |
| Customer Portal | `cust002` | `customer` (`CUST-002`) | `DemoCustomer@2026` |
| Customer Portal | `cust028` | `customer` (`CUST-028`, 0 loans) | `DemoCustomer@2026` |
| Employee Workbench | `lsa01`, `lsa02` | `loan_servicing_agent` | `DemoEmployee@2026` |
| Employee Workbench | `rm01`, `rm02` | `relationship_manager` | `DemoEmployee@2026` |

### Option B — Developer Bearer Token CLI

```powershell
.\.venv\Scripts\python.exe -m backend.app.core.auth --role customer --actor-id cust-user-1 --customer-id CUST-001
.\.venv\Scripts\python.exe -m backend.app.core.auth --role loan_servicing_agent --actor-id lsa-employee-1
.\.venv\Scripts\python.exe -m backend.app.core.auth --role relationship_manager --actor-id rm-manager-1
```

## 6. Database Backup (SQLite Online Backup API)

```powershell
.\.venv\Scripts\python.exe -m backend.scripts.backup_db
```

## 7. Refresh Live ChromaDB Policy Metadata (Already Applied / Optional)

The local `chroma_db/` collection (`7` chunks) has been updated via metadata-only `collection.update()` to include `doc_version="demo-v1"`, `content_hash`, `is_fictional_demo=True`, and `source_type="fictional_demo_policy"` (with verified backup under `backend/data/backups/chroma_db_backup_20261227`). For a brand-new environment, initialize or refresh policy metadata with:

```powershell
.\.venv\Scripts\python.exe -m backend.scripts.init_policy_index --force
```
