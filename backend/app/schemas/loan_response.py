from __future__ import annotations

from typing import Literal, Optional, Dict, Any, List
from pydantic import BaseModel, Field
from datetime import datetime


class LoanResponse(BaseModel):
    """Response model for loan servicing request API.
    
    Provides consistent, typed responses for all API endpoints.
    """
    
    #: Unique identifier for the request (server-generated UUID)
    request_id: str = Field(..., description="Unique request identifier")
    
    #: Current status of the request
    status: Literal[
        "submitted",
        "under_investigation", 
        "awaiting_info",
        "awaiting_approval",
        "approved",
        "rejected",
        "resolved"
    ] = Field(..., description="Current request status")
    
    #: Human-readable description of the current step
    current_step: str = Field(
       ..., 
        description="Current step in the workflow (e.g. 'Under Investigation', 'Awaiting Approval')"
    )
    
    #: Timestamp when the request was created (server-generated)
    created_at: datetime = Field(
        ..., 
        description="Timestamp when the request was first created"
    )
    
    #: Optional error message if the request encountered a problem
    error: Optional[str] = Field(
        None, 
        description="Error message if request processing failed"
    )
    
    #: Optional AI-generated recommendation (when available)
    recommendation: Optional[str] = Field(
        None, 
        description="AI-generated recommendation text (when available)"
    )
    
    #: Evidence-backed explanation (when available)
    explanation: Optional[str] = Field(
        None, 
        description="Evidence-backed explanation with policy references (when available)"
    )
    
    #: Current investigation step or sub-status
    current_step_detail: Optional[str] = Field(
        None, 
        description="Detailed current step (optional)"
    )
    
    #: Audit trail summary (truncated)
    audit_summary: Optional[str] = Field(
        None, 
        description="Brief audit trail summary (optional)"
    )
    
    #: Model example for documentation
    model_config = {
        "json_schema_extra": {
            "example": {
                "request_id": "req-001",
                "status": "submitted",
                "current_step": "submitted",
                "created_at": "2024-01-15T10:30:00Z",
                "error": None
            }
        }
    }
