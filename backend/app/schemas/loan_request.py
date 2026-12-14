from __future__ import annotations

from typing import Literal, Optional, Dict, Any
from pydantic import BaseModel, Field, field_validator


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

    #: Optional customer-provided context (e.g., specific details about the request)
    context: Optional[Dict[str, Any]] = Field(
        None, description="Optional customer-provided context or message body"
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
