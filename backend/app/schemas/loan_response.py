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

    #: Structured Explainable AI breakdown
    explainability: Optional[Dict[str, Any]] = Field(
        None,
        description="Structured breakdown distinguishing facts, calculations, policy citations, unknowns, AI summary, and human authority",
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

    #: Extended Group 4 investigation & HITL fields
    customer_id: Optional[str] = Field(None, description="Customer identifier")
    loan_id: Optional[str] = Field(None, description="Loan identifier")
    request_type: Optional[str] = Field(None, description="Official servicing request type")
    review_stage: Optional[str] = Field(None, description="Human review stage progression")
    lsa_review_completed: Optional[bool] = Field(None, description="Whether mandatory LSA review is complete")
    escalation_required: Optional[bool] = Field(None, description="Whether manual escalation is required")
    eligibility_status: Optional[str] = Field(None, description="eligible | ineligible | cannot_determine")
    eligibility_conditions: Optional[Dict[str, Any]] = Field(None, description="Met, unmet, and unknown conditions")
    informational_findings: Optional[List[Dict[str, Any]]] = Field(None, description="Process and disclosure notes")
    policy_findings: Optional[List[Dict[str, Any]]] = Field(None, description="Retrieved RAG policy citations")
    calculation_results: Optional[Dict[str, Any]] = Field(None, description="Deterministic financial calculation outputs")
    document_checklist: Optional[Dict[str, Any]] = Field(None, description="Policy document checklist")
    customer_profile: Optional[Dict[str, Any]] = Field(None, description="Verified customer profile from CSV")
    loan_details: Optional[Dict[str, Any]] = Field(None, description="Verified loan details from CSV")
    payment_history: Optional[List[Dict[str, Any]]] = Field(None, description="Verified loan payment history from CSV")
    missing_information: Optional[List[str]] = Field(None, description="Explicit missing or pending information")
    clarification_prompt: Optional[str] = Field(None, description="Pending clarification prompt for customer")
    decision: Optional[str] = Field(None, description="Final human decision (approved / rejected)")
    feedback: Optional[str] = Field(None, description="Employee decision feedback")
    decided_by: Optional[str] = Field(None, description="Employee actor ID who recorded final decision")
    decided_at: Optional[str] = Field(None, description="ISO timestamp of final employee decision")
    lsa_review: Optional[Dict[str, Any]] = Field(
        None,
        description="Stage 1 LSA review summary (employee-only; redacted from customer responses)",
    )
    version: Optional[int] = Field(None, description="Optimistic concurrency version")
    updated_at: Optional[datetime] = Field(None, description="Last workflow update timestamp")
    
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
