from __future__ import annotations

from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DocumentBase64UploadRequest(BaseModel):
    """JSON-based secure upload schema (works without external multipart dependency)."""

    model_config = ConfigDict(extra="forbid")

    customer_id: str = Field(..., min_length=1, max_length=64)
    document_category: str = Field(..., min_length=2, max_length=120)
    filename: str = Field(..., min_length=3, max_length=180)
    content_type: Optional[str] = Field(default=None, max_length=100)
    content_base64: str = Field(..., min_length=1, description="Base64-encoded file bytes")
    loan_id: Optional[str] = Field(default=None, max_length=64)
    request_id: Optional[str] = Field(default=None, max_length=64)
    expiry_date: Optional[str] = Field(default=None, max_length=32)

    @field_validator("expiry_date")
    @classmethod
    def validate_expiry_date(cls, v: Optional[str]) -> Optional[str]:
        if v is None or not v.strip():
            return None
        cleaned = v.strip()
        try:
            date.fromisoformat(cleaned)
        except ValueError as exc:
            raise ValueError("expiry_date must be a valid YYYY-MM-DD date") from exc
        return cleaned


class DocumentVerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["verified", "rejected", "expired"]
    notes: str = Field(default="", max_length=1000)


class UploadedDocumentResponse(BaseModel):
    """Public metadata for uploaded documents (never exposes server disk paths or storage keys)."""

    document_id: str
    customer_id: str
    loan_id: Optional[str] = None
    request_id: Optional[str] = None
    document_category: str
    original_filename: str
    content_type: str
    file_size_bytes: int
    sha256_hash: str
    verification_status: str
    uploaded_by: str
    uploaded_role: str
    verified_by: Optional[str] = None
    verified_at: Optional[str] = None
    verification_notes: Optional[str] = None
    expiry_date: Optional[str] = None
    storage_provider: str
    created_at: str
    updated_at: str
