# Demo Login Guide — Local Evaluation Only

> **CRITICAL:** These accounts are seeded **only** when `APP_ENV != production` and use strictly fictional demonstration data (`CUST-001`, `CUST-002`, `CUST-028`). Never deploy demo accounts or demo passwords to production. Development-only **Use** buttons autofill both username and password strictly when `import.meta.env.DEV && import.meta.env.VITE_DEMO_MODE === "true"`. Production builds (`npm run build`) exclude the Demo Accounts UI and demo credentials completely.

## Starting Both Separate Portals in Demo Mode

```powershell
# Terminal 1 — FastAPI Backend (http://127.0.0.1:8000)
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — Customer Portal (http://localhost:5173)
# .env.development enables VITE_DEMO_MODE=true automatically for `npm run dev`
# (ignored by `npm run build`). To hide the panel in dev, set $env:VITE_DEMO_MODE="false".
cd frontend/customer-portal
npm run dev

# Terminal 3 — Employee Dashboard (http://localhost:3000)
# .env.development enables VITE_DEMO_MODE=true automatically for `npm run dev`
# (ignored by `npm run build`). To hide the panel in dev, set $env:VITE_DEMO_MODE="false".
cd frontend/employee-dashboard
npm run dev
```

*(Standard `npm run build` runs in `production` mode, ignores `.env.development`, and strips both the Demo Accounts UI and demo credentials completely from production bundles. In development mode, clicking **Use** autofills both username and password.)*

## Customer Portal Accounts (`http://localhost:5173`)

Default local development password (overridable via `DEMO_CUSTOMER_PASSWORD` env var before seeding): **`DemoCustomer@2026`**

| Username | Linked Customer | Scenario |
|---|---|---|
| `cust001` | `CUST-001` (`Aarav Sharma`) | Customer with active loan (`LOAN-001`) and existing requests |
| `cust002` | `CUST-002` | Customer with active loan |
| `cust028` | `CUST-028` (`Shruti Pillai`) | Customer with **no linked loan** (request submission blocked in UI & API) |

## Employee Dashboard Accounts (`http://localhost:3000`)

Default local development password (overridable via `DEMO_EMPLOYEE_PASSWORD` env var before seeding): **`DemoEmployee@2026`**

| Username | Role | Permissions |
|---|---|---|
| `lsa01`, `lsa02` | `loan_servicing_agent` | Review queue, inspect evidence, complete Stage 1 review, request clarification, escalate (cannot approve/reject) |
| `rm01`, `rm02` | `relationship_manager` | Final approve / reject (with rationale) / clarify / escalate after mandatory Stage 1 LSA review by a different employee |

## Developer Token CLI (Optional, Non-Production Only)

Hidden from evaluator-facing and production builds. To enable the UI tab locally in dev mode, start Vite with `$env:VITE_ENABLE_DEV_TOKEN="true"`. To generate a token directly:

```powershell
.\.venv\Scripts\python.exe -m backend.app.core.auth --role customer --actor-id cust-user-1 --customer-id CUST-001
.\.venv\Scripts\python.exe -m backend.app.core.auth --role loan_servicing_agent --actor-id lsa-employee-1
.\.venv\Scripts\python.exe -m backend.app.core.auth --role relationship_manager --actor-id rm-manager-1
```
