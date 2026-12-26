from __future__ import annotations

import os
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.app.api.routes import router
from backend.app.core.auth import api_rate_limiter, get_client_ip
from backend.app.core.config import (
    DEFAULT_CORS_ORIGINS,
    FREEllmAPI_BASE_URL,
    FREEllmAPI_CHROMA_DB_PATH,
    get_cors_origins,
    get_settings,
)
from backend.app.core.llm_client import FreeLLMAPIClient, get_llm_client
from backend.app.core.logging_config import configure_logging, get_logger, request_id_var
from backend.app.core.prompts import format_agent_prompt
from backend.app.workflows.loan_workflow import LoanWorkflowRunner
from backend.app.workflows.persistence import init_db
from backend.app.workflows.state import StateStatus, WorkflowState, create_state

logger = get_logger("main")


def _get_cors_origins() -> list[str]:
    return get_cors_origins()


@asynccontextmanager
async def _lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings["log_level"])
    logger.info(
        "Starting Autonomous Loan Servicing Backend (env=%s, chroma=%s, llm_summary=%s, api_key_configured=%s)",
        settings["app_env"],
        settings["chroma_db_path"],
        settings["enable_llm_summary"],
        bool(settings["freellmapi_api_key"]),
        extra={"event": "startup"},
    )

    llm_client = get_llm_client()
    logger.info("LLM client initialized: %s", type(llm_client).__name__, extra={"event": "llm_init"})

    if getattr(app.state, "workflow_runner", None) is None:
        init_db()
        app.state.workflow_runner = LoanWorkflowRunner()

    # Seed non-production demo accounts only when APP_ENV != production
    if settings["app_env"] != "production":
        try:
            from backend.app.core.auth_service import ensure_demo_users

            ensure_demo_users(app.state.workflow_runner.store)
        except Exception as exc:
            logger.warning("Demo user seeding skipped: %s", type(exc).__name__, extra={"event": "demo_seed_warn"})

    logger.info("Autonomous Loan Servicing System – Backend Ready", extra={"event": "ready"})
    yield
    logger.info("Shutting down Autonomous Loan Servicing Backend", extra={"event": "shutdown"})


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()
    configure_logging(settings["log_level"])

    docs_url = "/docs" if settings["docs_enabled"] else None
    redoc_url = "/redoc" if settings["docs_enabled"] else None
    openapi_url = "/openapi.json" if settings["docs_enabled"] else None

    app = FastAPI(
        title="Autonomous Loan Servicing System",
        description=(
            "PitchCoders – Autonomous Loan Servicing Backend. "
            "Combines deterministic financial math, ChromaDB Policy RAG (fictional demo policies), "
            "LangGraph orchestration, and mandatory human-in-the-loop (LSA -> RM) authorization."
        ),
        version="2.0.0",
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_url=openapi_url,
        lifespan=_lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=_get_cors_origins(),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Accept",
            "Idempotency-Key",
            "X-Request-ID",
        ],
        expose_headers=["X-Request-ID", "X-Total-Count"],
    )

    @app.middleware("http")
    async def request_context_and_security_headers(request: Request, call_next):
        incoming_id = request.headers.get("X-Request-ID", "").strip()
        req_id = incoming_id[:64] if incoming_id else str(uuid.uuid4())
        token = request_id_var.set(req_id)
        started = time.perf_counter()

        # Single-process in-memory API rate limiting (excludes health/ready probes).
        # Multi-replica deployments require Redis or API gateway rate limiting.
        path = request.url.path
        if path.startswith("/api/v1/") and path not in ("/api/v1/health", "/api/v1/ready"):
            current_settings = get_settings()
            client_ip = get_client_ip(request, set(current_settings["trusted_proxy_ips"]))
            if not api_rate_limiter.check_and_record(
                f"api:{client_ip}",
                max_attempts=current_settings["api_rate_limit_per_minute"],
                window_seconds=60,
            ):
                request_id_var.reset(token)
                return JSONResponse(
                    status_code=429,
                    content={"detail": "API rate limit exceeded. Please slow down and retry."},
                    headers={
                        "X-Request-ID": req_id,
                        "Retry-After": "60",
                        "X-Content-Type-Options": "nosniff",
                        "X-Frame-Options": "DENY",
                    },
                )

        try:
            response = await call_next(request)
        except Exception:
            duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
            logger.exception(
                "Unhandled server error",
                extra={
                    "event": "unhandled_error",
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": 500,
                    "duration_ms": duration_ms,
                },
            )
            request_id_var.reset(token)
            return JSONResponse(
                status_code=500,
                content={"detail": "Internal server error", "request_id": req_id},
                headers={"X-Request-ID": req_id},
            )

        duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
        response.headers["X-Request-ID"] = req_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        if request.url.path.startswith("/api/v1/auth"):
            response.headers["Cache-Control"] = "no-store"
            response.headers["Pragma"] = "no-cache"

        logger.info(
            "HTTP request completed",
            extra={
                "event": "http_request",
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        request_id_var.reset(token)
        return response

    app.include_router(router)
    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn

    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    reload_flag = os.getenv("APP_ENV", "development").strip().lower() != "production"
    uvicorn.run("backend.app.main:app", host=host, port=port, reload=reload_flag)
