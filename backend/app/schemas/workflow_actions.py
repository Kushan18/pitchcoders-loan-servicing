from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _validate_optional_iso_date(value: Optional[str], field_name: str) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    try:
        date.fromisoformat(cleaned)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a valid YYYY-MM-DD date") from exc
    return cleaned


class ClarificationResponsePayload(BaseModel):
    """Strict allowlisted schema for customer clarification responses."""

    model_config = ConfigDict(extra="forbid")

    customer_response: Optional[str] = Field(None, max_length=2000)
    loan_id: Optional[str] = Field(None, max_length=64)
    requested_new_date: Optional[str] = Field(None, max_length=32)
    request_date: Optional[str] = Field(None, max_length=32)

    @field_validator("customer_response", "loan_id")
    @classmethod
    def strip_optional_text(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned if cleaned else None

    @field_validator("requested_new_date")
    @classmethod
    def validate_requested_new_date(cls, v: Optional[str]) -> Optional[str]:
        return _validate_optional_iso_date(v, "requested_new_date")

    @field_validator("request_date")
    @classmethod
    def validate_request_date(cls, v: Optional[str]) -> Optional[str]:
        return _validate_optional_iso_date(v, "request_date")

    @model_validator(mode="after")
    def require_at_least_one_field(self) -> "ClarificationResponsePayload":
        if not any(
            (
                self.customer_response,
                self.loan_id,
                self.requested_new_date,
                self.request_date,
            )
        ):
            raise ValueError("Clarification response must contain at least one non-empty allowlisted field")
        return self


class ClarificationSubmitRequest(BaseModel):
    """Customer clarification payload to resume an awaiting_info workflow."""

    model_config = ConfigDict(extra="forbid")

    response: ClarificationResponsePayload = Field(
        ..., description="Allowlisted clarification fields provided by customer"
    )
    expected_version: Optional[int] = Field(None, description="Optional optimistic concurrency version")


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
