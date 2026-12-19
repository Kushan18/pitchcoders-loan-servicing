from __future__ import annotations

from datetime import date
from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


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


class LoanRequestContext(BaseModel):
    """Strict allowlisted customer context accepted at request intake."""

    model_config = ConfigDict(extra="forbid")

    loan_id: Optional[str] = Field(None, max_length=64, description="Target customer loan identifier")
    message: Optional[str] = Field(None, max_length=2000, description="Customer message")
    customer_note: Optional[str] = Field(None, max_length=2000, description="Customer note")
    description: Optional[str] = Field(None, max_length=2000, description="Request description")
    requested_new_date: Optional[str] = Field(None, max_length=32, description="Requested due date (YYYY-MM-DD)")
    request_date: Optional[str] = Field(None, max_length=32, description="Submission date (YYYY-MM-DD)")

    @field_validator("loan_id", "message", "customer_note", "description")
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


class LoanRequest(BaseModel):
    """Request model for submitting a loan servicing request.

    This is the canonical request schema for all five official customer request types:
    1. payment_change    – Why did my loan payment change?
    2. payment_deferral  – Can I defer my next payment?
    3. payment_date_change – Can I change my payment date?
    4. loan_modification – Am I eligible for a loan modification?
    5. documents_needed – What documents do I need to submit?
    """

    #: Unique identifier for the customer (provided by the customer or session)
    customer_id: str = Field(..., description="Customer identifier")

    #: The type of loan servicing request (must be one of the 5 official types)
    request_type: Literal[
        "payment_change",
        "payment_deferral",
        "payment_date_change",
        "loan_modification",
        "documents_needed",
    ] = Field(..., description="Type of loan servicing request")

    #: Strict allowlisted customer-provided context
    context: Optional[LoanRequestContext] = Field(
        None, description="Allowlisted customer-provided context or message body"
    )

    #: Validation: ensure request_type is one of the 5 official types
    @field_validator("request_type")
    @classmethod
    def validate_request_type(cls, v: str) -> str:
        allowed = [
            "payment_change",
            "payment_deferral",
            "payment_date_change",
            "loan_modification",
            "documents_needed",
        ]
        if v not in allowed:
            raise ValueError(
                f"Invalid request_type '{v}'. Must be one of: {allowed}"
            )
        return v

    #: Validation: customer_id must not be empty
    @field_validator("customer_id")
    @classmethod
    def validate_customer_id(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("customer_id must not be empty")
        return v.strip()

    # Model example for documentation
    model_config = {
        "json_schema_extra": {
            "example": {
                "customer_id": "CUST-001",
                "request_type": "payment_change",
                "context": {"message": "Why did my EMI increase from ₹25,000 to ₹27,000?"}
            }
        }
    }
