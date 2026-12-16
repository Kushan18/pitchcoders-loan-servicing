from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field, field_validator


class ClarificationSubmitRequest(BaseModel):
    """Customer clarification payload to resume an awaiting_info workflow."""

    response: Dict[str, Any] = Field(..., description="Clarification key-value fields provided by customer")
    expected_version: Optional[int] = Field(None, description="Optional optimistic concurrency version")

    @field_validator("response")
    @classmethod
    def validate_non_empty_response(cls, v: Dict[str, Any]) -> Dict[str, Any]:
        if not v or not any(val is not None and str(val).strip() != "" for val in v.values()):
            raise ValueError("Clarification response must contain at least one non-empty field")
        return v


class LSAReviewRequest(BaseModel):
    """Loan Servicing Agent review action payload."""

    action: Literal["complete_review", "clarify", "escalate"] = Field(
        "complete_review",
        description="LSA review action",
    )
    notes: str = Field("", description="Reviewer notes or escalation justification")
    clarification_prompt: Optional[str] = Field(None, description="Prompt shown to customer if action='clarify'")
    missing_fields: Optional[List[str]] = Field(None, description="Optional list of missing field names")
    expected_version: Optional[int] = Field(None, description="Optional optimistic concurrency version")


class RMDecisionRequest(BaseModel):
    """Relationship Manager final decision action payload."""

    decision: Literal["approve", "reject", "escalate", "clarify"] = Field(
        ...,
        description="Relationship Manager decision",
    )
    feedback: str = Field("", description="Decision feedback (mandatory for reject and escalate)")
    clarification_prompt: Optional[str] = Field(None, description="Prompt shown to customer if decision='clarify'")
    missing_fields: Optional[List[str]] = Field(None, description="Optional list of missing field names")
    expected_version: Optional[int] = Field(None, description="Optional optimistic concurrency version")


class AuditEventResponse(BaseModel):
    event_id: str
    request_id: str
    sequence_no: int
    timestamp: str
    event_type: str
    actor_id: str
    actor_role: str
    from_status: Optional[str] = None
    to_status: Optional[str] = None
    summary: str
    payload: Dict[str, Any] = Field(default_factory=dict)


class NotificationResponse(BaseModel):
    notification_id: str
    request_id: str
    customer_id: str
    status_at_notification: str
    message: str
    created_at: str
    read_at: Optional[str] = None
