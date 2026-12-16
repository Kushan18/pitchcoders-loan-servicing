from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.core.config import get_settings, FREEllmAPI_BASE_URL, FREEllmAPI_CHROMA_DB_PATH
from backend.app.core.llm_client import FreeLLMAPIClient, get_llm_client
from backend.app.core.prompts import format_agent_prompt
from backend.app.api.routes import router
from backend.app.workflows.loan_workflow import LoanWorkflowRunner
from backend.app.workflows.persistence import init_db
from backend.app.workflows.state import create_state, StateStatus, WorkflowState

DEFAULT_CORS_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5174",
]


def _get_cors_origins() -> list[str]:
    raw = os.getenv("CORS_ORIGINS", "").strip()
    if not raw:
        return DEFAULT_CORS_ORIGINS
    return [o.strip() for o in raw.split(",") if o.strip()]


@asynccontextmanager
async def _lifespan(app: FastAPI):
    try:
        config = get_settings()
        print("Configuration loaded:")
        print(f"  - FreeLLMAPI Base URL: {config['freellmapi_base_url']}")
        print(f"  - Model alias: {config['freellmapi_model']}")
        print(f"  - ChromaDB path: {config['chroma_db_path']}")
        print(f"  - API key configured: {bool(config['freellmapi_api_key'])}")
    except Exception as e:
        config = {}
        print(f"Configuration warning: {e}")

    llm_client = get_llm_client()
    print(f"LLM client initialized: {type(llm_client).__name__}")

    if getattr(app.state, "workflow_runner", None) is None:
        init_db()
        app.state.workflow_runner = LoanWorkflowRunner()

    print("=" * 50)
    print("Autonomous Loan Servicing System – Backend Ready")
    print("=" * 50)
    yield


# ---------------------------------------------------------------------------
# FastAPI application assembly
# ---------------------------------------------------------------------------

def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    get_settings()

    app = FastAPI(
        title="Autonomous Loan Servicing System",
        description="Virtusa Jatayu Stage 2 POC – Autonomous Loan Servicing Backend",
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=_lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=_get_cors_origins(),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(router)
    return app


# Allow running as: uvicorn backend.app.main:app --reload
app = create_app()

# For direct execution
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.app.main:app", host="0.0.0.0", port=8000, reload=True)
