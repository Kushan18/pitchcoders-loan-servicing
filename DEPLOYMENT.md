# Deployment Guide

This guide covers containerized deployment with Docker Compose and CI/CD via GitHub Actions.

## Container Artifacts

- Backend image: [Dockerfile.backend](file:///c:/Users/kusha/Desktop/Virtusa-Jatayu/Dockerfile.backend) (Python 3.11-slim, non-root `appuser`, healthcheck). Copies only application code, CSV fixtures, migrations, and fictional demo policy PDFs — never `.env`, local DBs, or untracked `chroma_db/`. On startup, `python -m backend.scripts.init_policy_index` idempotently initializes `/app/chroma_db` if empty.
- Customer Portal image: [Dockerfile](file:///c:/Users/kusha/Desktop/Virtusa-Jatayu/frontend/customer-portal/Dockerfile) (multi-stage Node 22 build → Nginx 1.27 Alpine SPA).
- Employee Workbench image: [Dockerfile](file:///c:/Users/kusha/Desktop/Virtusa-Jatayu/frontend/employee-dashboard/Dockerfile) (multi-stage Node 22 build → Nginx 1.27 Alpine SPA).
- Nginx security headers & SPA routing: [nginx.spa.conf](file:///c:/Users/kusha/Desktop/Virtusa-Jatayu/frontend/nginx.spa.conf).
- Orchestration: [docker-compose.yml](file:///c:/Users/kusha/Desktop/Virtusa-Jatayu/docker-compose.yml). Note: active runtime persistence currently uses SQLite WAL (`WORKFLOW_DB_PATH`). PostgreSQL 16 is placed under `profiles: ["postgres"]` as an optional future-target database initialized with `001_initial_schema.sql`.

## Pre-Deployment Checklist

1. Generate a strong random `AUTH_SECRET_KEY` (minimum 32 random bytes; never use placeholder strings).
2. Only if using the optional PostgreSQL profile (`--profile postgres`), set `POSTGRES_PASSWORD`, `POSTGRES_USER`, and `POSTGRES_DB` in `.env` (never commit `.env`). The default stack uses SQLite WAL (`WORKFLOW_DB_PATH`).
3. Confirm `APP_ENV=production` so demo user seeding, dev token CLI, `/docs`, and internal DB path exposure are disabled.
4. Set `CORS_ORIGINS` to exact production frontend origins (no wildcards).
5. Configure TLS/HTTPS termination at your reverse proxy / ingress controller.
6. Verify backups exist before any schema change (`python -m backend.scripts.backup_db`).

## Docker Compose Deployment

```powershell
# Default startup (active SQLite runtime — requires strong AUTH_SECRET_KEY in .env)
docker compose up -d --build
docker compose ps

# Optional future-target PostgreSQL 16 profile (requires POSTGRES_PASSWORD in .env)
# Note: active backend runtime still uses SQLite WAL until a PostgreSQL adapter is wired.
docker compose --profile postgres up -d --build
```

Service URLs:
- Backend API: `http://localhost:8000` (`/api/v1/health`, `/api/v1/ready`)
- Customer Portal: `http://localhost:5173`
- Employee Workbench: `http://localhost:3000`

Persistent Docker volumes:
- `pg_data` (PostgreSQL 16 data; schema initialized via `001_initial_schema.sql`)
- `workflow_data` (SQLite workflow DB & LangGraph checkpoints)
- `upload_data` (securely uploaded customer documents)
- `chroma_data` (ChromaDB policy vector store)

## CI/CD Pipeline

[.github/workflows/ci.yml](file:///c:/Users/kusha/Desktop/Virtusa-Jatayu/.github/workflows/ci.yml) runs on every push and pull request to `main`:
1. `backend-tests`: Installs Python 3.11 deps, indexes fictional demo policy PDFs, executes all 8 backend unittest modules.
2. `frontend-customer-portal`: `npm ci`, `npm test`, `npm run build`.
3. `frontend-employee-dashboard`: `npm ci`, `npm test`, `npm run build`.

## Notes on Unverified External Targets

- Docker build/runtime and PostgreSQL container startup were **not executed** in this environment (`docker info` reported the Docker Desktop daemon pipe unavailable). Validate `docker compose up --build` in your target container environment before production cutover.
- Runtime PostgreSQL adapter switching (beyond the provided DDL and `requirements-postgres.txt`) remains a recommended next step for multi-replica HA deployments.
