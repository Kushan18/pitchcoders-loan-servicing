from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.core.config import get_settings, FREEllmAPI_BASE_URL, FREEllmAPI_CHROMA_DB_PATH
from backend.app.core.llm_client import FreeLLMAPIClient, get_llm_client
from backend.app.core.prompts import format_agent_prompt
from backend.app.api.routes import router
from backend.app.workflows.loan_workflow import LoanWorkflowRunner
from backend.app.workflows.persistence import init_db
from backend.app.workflows.state import create_state, StateStatus, WorkflowState

# ---------------------------------------------------------------------------
# FastAPI application assembly
# ---------------------------------------------------------------------------

def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    
    settings = get_settings()
    
    app = FastAPI(
        title="Autonomous Loan Servicing System",
        description="Phase 1 – Schema, Configuration & Backend Foundation",
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
    )
    
    # CORS – configure for frontend origin (placeholder for Phase 2)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # will be restricted to frontend domain in Phase 3
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    
    # Include API routes
    app.include_router(router)
    
    # Startup event
    @app.on_event("startup")
    async def startup_event() -> None:
        # Validate configuration on startup
        try:
            config = get_settings()
            # Verify FreeLLMAPI gateway reachability (basic check)
            # In production, this would be a health check; in Phase 1 we just log
            print(f"Configuration loaded:")
            print(f"  - FreeLLMAPI Base URL: {config['freellmapi_base_url']}")
            print(f"  - Model alias: {config['freellmapi_model']}")
            print(f"  - ChromaDB path: {config['chroma_db_path']}")
            print(f"  - API key configured: {bool(config['freellmapi_api_key'])}")
        except Exception as e:
            print(f"Configuration warning: {e}")
        
        # Initialize the LLM client (will be used in later phases)
        llm_client = get_llm_client()
        print(f"LLM client initialized: {type(llm_client).__name__}")
        
        # Initialize persistent workflow database and LangGraph runner
        if getattr(app.state, "workflow_runner", None) is None:
            init_db()
            app.state.workflow_runner = LoanWorkflowRunner()

        # Print startup summary
        print("=" * 50)
        print("Autonomous Loan Servicing System – Phase 1 Started")
        print("=" * 50)
        print(f"  • FreeLLMAPI gateway: {config['freellmapi_base_url']}")
        print(f"  • Model: {config['freellmapi_model']}")
        print(f"  • ChromaDB path: {config['chroma_db_path']}")
        print(f"  • API endpoints: /api/v1/requests, /api/v1/requests/{{id}}, /api/v1/health")
        print(f"  • Workflow state: TypedDict-based (LangGraph compatible)")
        print("=" * 50)
    
    return app


# Allow running as: uvicorn backend.app.main:app --reload
app = create_app()

# For direct execution
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.app.main:app", host="0.0.0.0", port=8000, reload=True)
