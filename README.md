# PitchCoders — Autonomous Loan Servicing System

AI-assisted autonomous loan servicing workflow combining deterministic Python `Decimal` financial calculations, persistent ChromaDB Policy RAG (fictional demonstration policies), synthetic banking CSV datasets, LangGraph state orchestration, bcrypt/JWT session security, secure document upload & verification, and mandatory human-in-the-loop (`LSA` → `RM`) authorization.

> **Important Disclosure:** All customer CSV records (`CUST-001`..`CUST-028`) and all 5 policy PDFs in `backend/data/policies/` are strictly **fictional demonstration material** and do not represent real banking regulations or customer data.

## Mandatory Business Workflow

Customer submits request → Supervisor classifies → Account Investigator retrieves verified data + deterministic EMI → Policy Agent retrieves cited fictional policy passages → Eligibility & Document Agent evaluates `met` / `unmet` / `unknown` conditions → Recommendation generated → **Loan Servicing Agent (LSA)** reviews → **Relationship Manager (RM)** (different employee) issues final decision → Customer sees updated status.

## Quick Start (Windows PowerShell)

```powershell
# 1. Backend API (http://127.0.0.1:8000)
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

# 2. Customer Portal (http://localhost:5173)
cd frontend/customer-portal; npm install; npm run dev

# 3. Employee Workbench (http://localhost:3000)
cd frontend/employee-dashboard; npm install; npm run dev
```

See [LOCAL_SETUP.md](file:///c:/Users/kusha/Desktop/Virtusa-Jatayu/LOCAL_SETUP.md) for demo login accounts, environment variables, and developer Bearer token CLI commands.

## Documentation Index

- [ARCHITECTURE.md](file:///c:/Users/kusha/Desktop/Virtusa-Jatayu/ARCHITECTURE.md) — System diagrams, agent responsibilities, and engineering guarantees
- [SECURITY.md](file:///c:/Users/kusha/Desktop/Virtusa-Jatayu/SECURITY.md) — Authentication, RBAC, upload hardening, and remaining limitations
- [DATABASE_DESIGN.md](file:///c:/Users/kusha/Desktop/Virtusa-Jatayu/DATABASE_DESIGN.md) — SQLite v2 schema, PostgreSQL 16 DDL, backup & rollback
- [API_DOCUMENTATION.md](file:///c:/Users/kusha/Desktop/Virtusa-Jatayu/API_DOCUMENTATION.md) — Complete `/api/v1` endpoint reference
- [DEPLOYMENT.md](file:///c:/Users/kusha/Desktop/Virtusa-Jatayu/DEPLOYMENT.md) — Docker Compose, Nginx SPA, and GitHub Actions CI/CD
- [LOCAL_SETUP.md](file:///c:/Users/kusha/Desktop/Virtusa-Jatayu/LOCAL_SETUP.md) — Windows local startup commands and demo credentials
- [TESTING.md](file:///c:/Users/kusha/Desktop/Virtusa-Jatayu/TESTING.md) — Test commands and verified execution results
- [CHANGELOG.md](file:///c:/Users/kusha/Desktop/Virtusa-Jatayu/CHANGELOG.md) — Detailed engineering change history

## Running Verification Tests

```powershell
# Backend & production-readiness test suite (8 modules)
.\.venv\Scripts\python.exe -m unittest `
  backend.tests.test_csv_validation `
  backend.tests.test_csv_integration `
  backend.tests.test_e2e_workflows `
  backend.tests.test_subgroup4a_persistence `
  backend.tests.test_subgroup4b_workflow `
  backend.tests.test_subgroup4c_api_auth `
  backend.tests.test_final_verification `
  backend.tests.test_production_readiness -v

# Frontends
cd frontend/customer-portal; npm test; npm run build
cd ../employee-dashboard; npm test; npm run build
```
