from __future__ import annotations

import datetime
import uuid
from typing import Dict, Optional

from fastapi import APIRouter, HTTPException, status

from backend.app.schemas.loan_request import LoanRequest
from backend.app.schemas.loan_response import LoanResponse
from backend.app.workflows.state import create_state, StateStatus, deserialize_state, serialize_state

router = APIRouter(prefix="/api/v1", tags=["loan-servicing"])

# In-memory request store (temporary – will be replaced by persistent storage in later phase)
# This demonstrates the data flow; production will use database / workflow persistence
_request_store: Dict[str, dict] = {}

# ── Phase 1 Endpoints ────────────────────────────────────────────────

@router.post("/requests", response_model=LoanResponse, status_code=201, 
             description="Submit a new loan servicing request")
async def submit_request(request: LoanRequest) -> LoanResponse:
    """Submit a new loan servicing request.
    
    Design notes:
    - Accepts request with customer_id and request_type (one of 5 official types)
    - Assigns a request_id and initial status
    - Returns request_id for subsequent status polling
    - Authentication/authorization handled separately (RBAC in Phase 4)
    - Status store is in-memory temporary; will be replaced by persistent storage
    """
    request_id = str(uuid.uuid4())
    now = datetime.datetime.now(datetime.timezone.utc)
    
    # Create initial state using the WorkflowState schema
    state_kwargs = {
        "request_id": request_id,
        "customer_id": request.customer_id,
        "request_type": request.request_type,
        "status": StateStatus.SUBMITTED,
        "created_at": now,
    }
    if request.context is not None:
        state_kwargs["context"] = request.context
    state = create_state(**state_kwargs)
    
    # Serialize and store temporarily
    state_dict = serialize_state(state)
    _request_store[request_id] = {
        "state": state_dict,
        "created_at": now,
        "authenticated": False,  # auth checked separately
    }
    
    return LoanResponse(
        request_id=request_id,
        status=StateStatus.SUBMITTED,
        current_step="submitted",
        created_at=now,
        error=None,
    )


@router.get("/requests/{request_id}", response_model=LoanResponse,
            description="Get request status and current state")
async def get_request(request_id: str) -> LoanResponse:
    """Get request status and current state.
    
    Design notes:
    - Customer can see their own requests
    - Employee/RM can see all requests (authz handled separately)
    - Returns the full state including all investigation findings
    - Status store is temporary in-memory; will be replaced by persistent storage
    """
    if request_id not in _request_store:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Request {request_id} not found"
        )
    
    stored = _request_store[request_id]
    state_dict = stored["state"]
    
    # Deserialize state for response
    state = deserialize_state(state_dict)
    
    # Determine current step based on status
    current_status = state["status"]
    step_map = {
        StateStatus.SUBMITTED: "submitted",
        StateStatus.UNDER_INVESTIGATION: "under_investigation",
        StateStatus.AWAITING_INFO: "awaiting_info",
        StateStatus.AWAITING_APPROVAL: "awaiting_approval",
        StateStatus.APPROVED: "approved",
        StateStatus.REJECTED: "rejected",
        StateStatus.RESOLVED: "resolved",
    }
    
    current_step = step_map.get(current_status, "submitted")
    created_at = (
        datetime.datetime.fromtimestamp(stored["created_at"], tz=datetime.timezone.utc)
        if isinstance(stored["created_at"], float)
        else stored["created_at"]
    )
    status_history = state.get("status_history") or []
    audit_summary = f"{len(status_history)} status transition(s)" if status_history else None
    
    return LoanResponse(
        request_id=request_id,
        status=current_status,
        current_step=current_step,
        created_at=created_at,
        error=None,
        recommendation=state.get("recommendation") or None,
        explanation=state.get("explanation") or None,
        current_step_detail=f"Request type: {state.get('request_type', 'unknown')}",
        audit_summary=audit_summary,
    )


@router.get("/health", status_code=200, description="Health check endpoint")
async def health_check() -> dict:
    """Simple health check endpoint."""
    return {
        "status": "ok",
        "service": "Autonomous Loan Servicing System Backend",
        "version": "Phase 1 – Foundation",
    }
