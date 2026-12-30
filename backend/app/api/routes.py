from __future__ import annotations

import base64
import binascii
import datetime
import sqlite3
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from fastapi.responses import Response as RawResponse

from backend.app.core.auth import (
    AuthenticatedUser,
    enforce_customer_ownership,
    get_client_ip,
    get_current_user,
    login_rate_limiter,
    require_roles,
)
from backend.app.core.auth_service import authenticate_user, logout_user, rotate_refresh_token
from backend.app.core.config import get_app_env, get_settings
from backend.app.rag import vector_store
from backend.app.rag.pdf_loader import normalize_pdf_text
from backend.app.schemas.auth_schemas import (
    LoginRequest,
    LogoutRequest,
    RefreshTokenRequest,
    TokenResponse,
    UserProfileResponse,
)
from backend.app.schemas.document_schemas import (
    DocumentBase64UploadRequest,
    DocumentVerificationRequest,
    UploadedDocumentResponse,
)
from backend.app.schemas.loan_request import LoanRequest
from backend.app.schemas.loan_response import LoanResponse
from backend.app.schemas.workflow_actions import (
    AuditEventResponse,
    ClarificationSubmitRequest,
    LSAReviewRequest,
    NotificationResponse,
    RMDecisionRequest,
)
from backend.app.services.document_storage import (
    DocumentValidationError,
    generate_stored_filename,
    get_document_storage,
    validate_document_upload,
)
from backend.app.services.loan_balance_service import (
    compute_authoritative_loan_progress,
    merge_payment_records,
)
from backend.app.tools import csv_data_loader, document_tool, loan_data_tool
from backend.app.tools.approval_tool import (
    AuthorizationActionError,
    InvalidApprovalActionError,
    ReviewPrerequisiteError,
    get_employee_queue,
)
from backend.app.workflows.loan_workflow import ClarificationError, LoanWorkflowRunner
from backend.app.workflows.persistence import (
    ConcurrencyConflictError,
    IdempotencyConflictError,
    PersistenceError,
    RequestNotFoundError,
)
from backend.app.workflows.state import StateStatus

router = APIRouter(prefix="/api/v1", tags=["loan-servicing"])

_STEP_MAP = {
    StateStatus.SUBMITTED.value: "submitted",
    StateStatus.UNDER_INVESTIGATION.value: "under_investigation",
    StateStatus.AWAITING_INFO.value: "awaiting_info",
    StateStatus.AWAITING_APPROVAL.value: "awaiting_approval",
    StateStatus.APPROVED.value: "approved",
    StateStatus.REJECTED.value: "rejected",
    StateStatus.RESOLVED.value: "resolved",
}

_ALLOWED_DOCUMENT_CATEGORIES = {spec["category"] for spec in document_tool.POLICY_DOCUMENT_CATEGORIES}


def get_workflow_runner(request: Request) -> LoanWorkflowRunner:
    """Resolve the persistent LoanWorkflowRunner from FastAPI app state."""
    runner = getattr(request.app.state, "workflow_runner", None)
    if runner is None:
        runner = LoanWorkflowRunner()
        request.app.state.workflow_runner = runner
    return runner


def _raise_http_for_error(exc: Exception) -> None:
    if isinstance(exc, RequestNotFoundError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    if isinstance(exc, AuthorizationActionError):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    if isinstance(exc, (ReviewPrerequisiteError, ConcurrencyConflictError, IdempotencyConflictError)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    if isinstance(exc, (InvalidApprovalActionError, ClarificationError, DocumentValidationError, ValueError)):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if isinstance(exc, (sqlite3.Error, PersistenceError)):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Workflow persistence store is temporarily unavailable",
        ) from exc
    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="An unexpected internal error occurred",
    ) from exc


def _parse_iso_dt(value: Any) -> Optional[datetime.datetime]:
    if isinstance(value, datetime.datetime):
        return value
    if isinstance(value, str) and value:
        return datetime.datetime.fromisoformat(value)
    return None


def _doc_row_to_response(row: Dict[str, Any]) -> UploadedDocumentResponse:
    """Convert DB document row to public response (never exposing server paths or storage_key)."""
    return UploadedDocumentResponse(
        document_id=row["document_id"],
        customer_id=row["customer_id"],
        loan_id=row.get("loan_id"),
        request_id=row.get("request_id"),
        document_category=row["document_category"],
        original_filename=row["original_filename"],
        content_type=row["content_type"],
        file_size_bytes=int(row["file_size_bytes"]),
        sha256_hash=row["sha256_hash"],
        verification_status=row["verification_status"],
        uploaded_by=row["uploaded_by"],
        uploaded_role=row["uploaded_role"],
        verified_by=row.get("verified_by"),
        verified_at=row.get("verified_at"),
        verification_notes=row.get("verification_notes"),
        expiry_date=row.get("expiry_date"),
        storage_provider=row.get("storage_provider", "local"),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _normalize_policy_findings_for_response(raw_findings: Any) -> List[Any]:
    """Return a copied policy_findings list with legacy PDF mojibake repaired for display only."""
    if not isinstance(raw_findings, list):
        return []
    normalized: List[Any] = []
    for item in raw_findings:
        if isinstance(item, dict):
            copied = dict(item)
            if isinstance(copied.get("text"), str):
                copied["text"] = normalize_pdf_text(copied["text"])
            normalized.append(copied)
        elif isinstance(item, str):
            normalized.append(normalize_pdf_text(item))
        else:
            normalized.append(item)
    return normalized


def _normalize_explainability_for_response(raw_explainability: Any) -> Optional[Dict[str, Any]]:
    """Return a copied explainability dict with legacy policy_evidence mojibake repaired for display only."""
    if not isinstance(raw_explainability, dict) or not raw_explainability:
        return None
    copied = dict(raw_explainability)
    raw_evidence = copied.get("policy_evidence")
    if isinstance(raw_evidence, list):
        norm_evidence: List[Any] = []
        for entry in raw_evidence:
            if isinstance(entry, dict):
                entry_copy = dict(entry)
                if isinstance(entry_copy.get("excerpt"), str):
                    entry_copy["excerpt"] = normalize_pdf_text(entry_copy["excerpt"])
                norm_evidence.append(entry_copy)
            else:
                norm_evidence.append(entry)
        copied["policy_evidence"] = norm_evidence
    return copied


def _record_to_loan_response(record: Dict[str, Any], *, viewer_role: str = "employee") -> LoanResponse:
    state = record["state"]
    current_status = record["status"]
    status_history = state.get("status_history") or []
    audit_summary = f"{len(status_history)} status transition(s)" if status_history else None
    is_customer = viewer_role == "customer"

    decided_at_raw = state.get("decided_at")
    decided_at_str = decided_at_raw.isoformat() if isinstance(decided_at_raw, datetime.datetime) else decided_at_raw

    # Never expose internal employee review notes or actor IDs to customers
    lsa_review_public = None
    raw_lsa = state.get("lsa_review")
    if isinstance(raw_lsa, dict) and not is_customer:
        lsa_review_public = {
            "completed": bool(raw_lsa.get("completed")),
            "reviewer_id": raw_lsa.get("reviewer_id"),
            "action": raw_lsa.get("action"),
            "notes": raw_lsa.get("notes"),
            "reviewed_at": raw_lsa.get("reviewed_at"),
        }

    return LoanResponse(
        request_id=record["request_id"],
        status=current_status,
        current_step=_STEP_MAP.get(current_status, current_status),
        created_at=_parse_iso_dt(record["created_at"]) or datetime.datetime.now(datetime.timezone.utc),
        error=None if is_customer else state.get("last_error"),
        recommendation=state.get("recommendation") or None,
        explanation=state.get("explanation") or None,
        explainability=_normalize_explainability_for_response(state.get("explainability")),
        current_step_detail=f"Request type: {record['request_type']} | review_stage: {record['review_stage']}",
        audit_summary=audit_summary,
        customer_id=record["customer_id"],
        loan_id=record.get("loan_id"),
        request_type=record["request_type"],
        review_stage=record["review_stage"],
        lsa_review_completed=record["lsa_review_completed"],
        escalation_required=record["escalation_required"],
        eligibility_status=state.get("eligibility_status"),
        eligibility_conditions=state.get("eligibility_conditions") or {},
        informational_findings=state.get("informational_findings") or [],
        policy_findings=_normalize_policy_findings_for_response(state.get("policy_findings")),
        calculation_results=state.get("calculation_results") or {},
        document_checklist=state.get("document_status") or {},
        customer_profile=state.get("customer_profile"),
        loan_details=state.get("loan_details"),
        payment_history=state.get("payment_history") or [],
        missing_information=state.get("missing_information") or [],
        clarification_prompt=state.get("clarification_prompt"),
        decision=state.get("decision"),
        feedback=state.get("feedback"),
        decided_by=None if is_customer else state.get("decided_by"),
        decided_at=decided_at_str,
        lsa_review=lsa_review_public,
        version=record["version"],
        updated_at=_parse_iso_dt(record["updated_at"]),
    )


def _validate_customer_loan_ownership(
    customer_id: str,
    loan_id: Optional[str],
    runner: LoanWorkflowRunner,
) -> Optional[str]:
    """Ensure any requested loan_id exists and belongs to customer_id before persisting/resuming."""
    if not isinstance(loan_id, str) or not loan_id.strip():
        return None
    clean_loan_id = loan_id.strip()
    if runner.has_injected_loan_fixture(customer_id, clean_loan_id):
        return clean_loan_id
    try:
        loan = csv_data_loader.get_loan(clean_loan_id)
    except (FileNotFoundError, csv_data_loader.CSVDataError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="CSV banking dataset store is temporarily unavailable",
        ) from exc
    if loan is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Loan '{clean_loan_id}' was not found for this customer",
        )
    if loan.get("customer_id") != customer_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Requested loan does not belong to the authenticated customer",
        )
    return clean_loan_id


# ---------------------------------------------------------------------------
# Authentication & Session Endpoints (Phase 3)
# ---------------------------------------------------------------------------


@router.post(
    "/auth/login",
    response_model=TokenResponse,
    tags=["authentication"],
    description="Authenticate with username and password (bcrypt) to receive access and rotating refresh tokens",
)
def login_route(
    body: LoginRequest,
    request: Request,
    runner: LoanWorkflowRunner = Depends(get_workflow_runner),
) -> TokenResponse:
    settings = get_settings()
    client_ip = get_client_ip(request, set(settings["trusted_proxy_ips"]))
    ip_key = f"login_ip:{client_ip}"
    rate_key = f"login:{client_ip}:{body.username.strip().lower()}"
    if not login_rate_limiter.check_and_record(
        ip_key,
        max_attempts=settings["login_rate_limit_ip_max_attempts"],
        window_seconds=settings["login_rate_limit_window_seconds"],
    ):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts from this address. Please wait before trying again.",
        )
    if not login_rate_limiter.check_and_record(
        rate_key,
        max_attempts=settings["login_rate_limit_max_attempts"],
        window_seconds=settings["login_rate_limit_window_seconds"],
    ):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Please wait before trying again.",
        )

    session = authenticate_user(runner.store, body.username, body.password)
    login_rate_limiter.reset(rate_key)
    return TokenResponse(**session)


@router.post(
    "/auth/refresh",
    response_model=TokenResponse,
    tags=["authentication"],
    description="Rotate a single-use refresh token to obtain a new access and refresh token pair",
)
def refresh_token_route(
    body: RefreshTokenRequest,
    runner: LoanWorkflowRunner = Depends(get_workflow_runner),
) -> TokenResponse:
    session = rotate_refresh_token(runner.store, body.refresh_token)
    return TokenResponse(**session)


@router.post(
    "/auth/logout",
    status_code=status.HTTP_200_OK,
    tags=["authentication"],
    description="Revoke the active access token and optional refresh token",
)
def logout_route(
    body: Optional[LogoutRequest] = None,
    runner: LoanWorkflowRunner = Depends(get_workflow_runner),
    user: AuthenticatedUser = Depends(get_current_user),
) -> Dict[str, str]:
    logout_user(runner.store, user, raw_refresh_token=(body.refresh_token if body else None))
    return {"status": "logged_out"}


@router.get(
    "/auth/me",
    response_model=UserProfileResponse,
    tags=["authentication"],
    description="Return the authenticated user's profile derived from the verified JWT",
)
def auth_me_route(
    runner: LoanWorkflowRunner = Depends(get_workflow_runner),
    user: AuthenticatedUser = Depends(get_current_user),
) -> UserProfileResponse:
    db_user = runner.store.get_user_by_id(user.actor_id)
    if db_user is not None:
        return UserProfileResponse(
            user_id=db_user["user_id"],
            username=db_user["username"],
            role=db_user["role"],
            customer_id=db_user.get("customer_id"),
            display_name=db_user["display_name"],
            is_demo_account=bool(db_user.get("is_demo_account")),
        )
    return UserProfileResponse(
        user_id=user.actor_id,
        username=user.actor_id,
        role=user.role,
        customer_id=user.customer_id,
        display_name=user.actor_id,
        is_demo_account=(user.env != "production"),
    )


# ---------------------------------------------------------------------------
# Loan Servicing Request Workflow Endpoints
# ---------------------------------------------------------------------------


@router.post(
    "/requests",
    response_model=LoanResponse,
    status_code=201,
    description="Submit a new loan servicing request and start the LangGraph investigation workflow",
)
def submit_request(
    request: LoanRequest,
    runner: LoanWorkflowRunner = Depends(get_workflow_runner),
    user: AuthenticatedUser = Depends(get_current_user),
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
) -> LoanResponse:
    enforce_customer_ownership(user, request.customer_id)
    ctx_dict = request.context.model_dump(exclude_none=True) if request.context is not None else None
    requested_loan_id = ctx_dict.get("loan_id") if ctx_dict else None
    _validate_customer_loan_ownership(request.customer_id, requested_loan_id, runner)
    # Reject request submission for known banking customers who have zero linked eligible loans
    if not requested_loan_id and not runner.has_injected_loan_fixture(request.customer_id, ""):
        try:
            existing_cust = csv_data_loader.get_customer(request.customer_id)
            if existing_cust is not None and len(csv_data_loader.get_customer_loans(request.customer_id)) == 0:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="No eligible loan is linked to this customer account.",
                )
        except HTTPException:
            raise
        except (FileNotFoundError, csv_data_loader.CSVDataError):
            pass
    try:
        record, _ = runner.start_request(
            customer_id=request.customer_id,
            request_type=request.request_type,
            context=ctx_dict,
            idempotency_key=idempotency_key,
            actor_id=user.actor_id,
            actor_role=user.role,
        )
        return _record_to_loan_response(record, viewer_role=user.role)
    except Exception as exc:
        _raise_http_for_error(exc)


@router.get(
    "/requests",
    response_model=List[LoanResponse],
    description="List loan servicing requests with optional filtering and pagination (customers see only their own)",
)
def list_requests(
    response: Response,
    status_filter: Optional[str] = Query(default=None, alias="status"),
    customer_id: Optional[str] = Query(default=None),
    review_stage: Optional[str] = Query(default=None),
    request_type: Optional[str] = Query(default=None),
    escalated_only: bool = Query(default=False),
    search: Optional[str] = Query(default=None, max_length=120),
    limit: Optional[int] = Query(default=None, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    runner: LoanWorkflowRunner = Depends(get_workflow_runner),
    user: AuthenticatedUser = Depends(get_current_user),
) -> List[LoanResponse]:
    effective_customer = customer_id
    if user.role == "customer":
        if customer_id is not None and customer_id != user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customers can only list their own requests",
            )
        effective_customer = user.customer_id

    total = runner.store.count_requests(
        customer_id=effective_customer,
        status=status_filter,
        review_stage=review_stage,
        request_type=request_type,
        escalated_only=escalated_only,
        search=search,
    )
    records = runner.store.list_requests(
        customer_id=effective_customer,
        status=status_filter,
        review_stage=review_stage,
        request_type=request_type,
        escalated_only=escalated_only,
        search=search,
        limit=limit,
        offset=offset,
    )
    response.headers["X-Total-Count"] = str(total)
    return [_record_to_loan_response(r, viewer_role=user.role) for r in records]


@router.get(
    "/requests/{request_id}",
    response_model=LoanResponse,
    description="Get request status, investigation findings, and current state",
)
def get_request(
    request_id: str,
    runner: LoanWorkflowRunner = Depends(get_workflow_runner),
    user: AuthenticatedUser = Depends(get_current_user),
) -> LoanResponse:
    try:
        record = runner.store.get_request(request_id)
    except Exception as exc:
        _raise_http_for_error(exc)
    enforce_customer_ownership(user, record["customer_id"])
    return _record_to_loan_response(record, viewer_role=user.role)


@router.post(
    "/requests/{request_id}/clarify",
    response_model=LoanResponse,
    description="Submit customer clarification and resume the workflow",
)
def submit_clarification_route(
    request_id: str,
    body: ClarificationSubmitRequest,
    runner: LoanWorkflowRunner = Depends(get_workflow_runner),
    user: AuthenticatedUser = Depends(require_roles("customer")),
) -> LoanResponse:
    try:
        existing = runner.store.get_request(request_id)
        enforce_customer_ownership(user, existing["customer_id"])
        clean_response = body.response.model_dump(exclude_none=True)
        if body.response.loan_id:
            _validate_customer_loan_ownership(existing["customer_id"], body.response.loan_id, runner)
        updated = runner.submit_clarification(
            request_id=request_id,
            customer_id=user.customer_id or user.actor_id,
            response_payload=clean_response,
            expected_version=body.expected_version,
        )
        return _record_to_loan_response(updated, viewer_role=user.role)
    except HTTPException:
        raise
    except Exception as exc:
        _raise_http_for_error(exc)


@router.get(
    "/requests/{request_id}/notifications",
    response_model=List[NotificationResponse],
    description="Retrieve customer notifications for a request",
)
def get_notifications_route(
    request_id: str,
    runner: LoanWorkflowRunner = Depends(get_workflow_runner),
    user: AuthenticatedUser = Depends(get_current_user),
) -> List[NotificationResponse]:
    try:
        record = runner.store.get_request(request_id)
    except Exception as exc:
        _raise_http_for_error(exc)
    enforce_customer_ownership(user, record["customer_id"])
    notifs = runner.store.get_notifications(request_id)
    return [NotificationResponse(**n) for n in notifs]


@router.get(
    "/employee/queue",
    response_model=List[LoanResponse],
    description="Retrieve pending employee review queue with optional filtering and pagination",
)
def employee_queue_route(
    response: Response,
    include_awaiting_info: bool = Query(default=True),
    request_type: Optional[str] = Query(default=None),
    escalated_only: bool = Query(default=False),
    search: Optional[str] = Query(default=None, max_length=120),
    limit: Optional[int] = Query(default=None, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    runner: LoanWorkflowRunner = Depends(get_workflow_runner),
    user: AuthenticatedUser = Depends(require_roles("loan_servicing_agent", "relationship_manager")),
) -> List[LoanResponse]:
    records = get_employee_queue(runner.store, include_awaiting_info=include_awaiting_info)
    if request_type:
        records = [r for r in records if r["request_type"] == request_type]
    if escalated_only:
        records = [r for r in records if r["escalation_required"]]
    if search and search.strip():
        needle = search.strip().lower()
        records = [
            r for r in records
            if needle in str(r.get("request_id", "")).lower()
            or needle in str(r.get("customer_id", "")).lower()
            or needle in str(r.get("loan_id") or "").lower()
            or needle in str(r.get("request_type", "")).lower()
        ]
    total = len(records)
    if limit is not None:
        records = records[offset : offset + limit]
    elif offset > 0:
        records = records[offset:]
    response.headers["X-Total-Count"] = str(total)
    return [_record_to_loan_response(r, viewer_role=user.role) for r in records]


@router.post(
    "/requests/{request_id}/review",
    response_model=LoanResponse,
    description="Record mandatory Loan Servicing Agent review before RM decision",
)
def lsa_review_route(
    request_id: str,
    body: LSAReviewRequest,
    runner: LoanWorkflowRunner = Depends(get_workflow_runner),
    user: AuthenticatedUser = Depends(require_roles("loan_servicing_agent")),
) -> LoanResponse:
    try:
        updated = runner.submit_lsa_review(
            request_id=request_id,
            reviewer_id=user.actor_id,
            reviewer_role=user.role,
            action=body.action,
            notes=body.notes,
            clarification_prompt=body.clarification_prompt,
            missing_fields=body.missing_fields,
            expected_version=body.expected_version,
        )
        return _record_to_loan_response(updated, viewer_role=user.role)
    except Exception as exc:
        _raise_http_for_error(exc)


@router.post(
    "/requests/{request_id}/decision",
    response_model=LoanResponse,
    description="Record Relationship Manager final approval or rejection after mandatory LSA review",
)
def rm_decision_route(
    request_id: str,
    body: RMDecisionRequest,
    runner: LoanWorkflowRunner = Depends(get_workflow_runner),
    user: AuthenticatedUser = Depends(require_roles("relationship_manager")),
) -> LoanResponse:
    try:
        updated = runner.submit_rm_decision(
            request_id=request_id,
            manager_id=user.actor_id,
            manager_role=user.role,
            decision=body.decision,
            feedback=body.feedback,
            clarification_prompt=body.clarification_prompt,
            missing_fields=body.missing_fields,
            expected_version=body.expected_version,
        )
        return _record_to_loan_response(updated, viewer_role=user.role)
    except Exception as exc:
        _raise_http_for_error(exc)


# ---------------------------------------------------------------------------
# Secure Document Management Endpoints (Phase 5)
# ---------------------------------------------------------------------------


@router.post(
    "/documents/upload",
    response_model=UploadedDocumentResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["documents"],
    description="Securely upload a customer document (validated type, magic bytes, size limit). Uploaded documents always start as 'pending' — never auto-verified.",
)
def upload_document_route(
    body: DocumentBase64UploadRequest,
    runner: LoanWorkflowRunner = Depends(get_workflow_runner),
    user: AuthenticatedUser = Depends(get_current_user),
) -> UploadedDocumentResponse:
    enforce_customer_ownership(user, body.customer_id)
    if body.document_category not in _ALLOWED_DOCUMENT_CATEGORIES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid document_category. Must be one of: {sorted(_ALLOWED_DOCUMENT_CATEGORIES)}",
        )
    if body.loan_id:
        _validate_customer_loan_ownership(body.customer_id, body.loan_id, runner)
    if body.request_id:
        try:
            req_record = runner.store.get_request(body.request_id)
        except RequestNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        if req_record["customer_id"] != body.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Target request does not belong to the specified customer",
            )

    settings = get_settings()
    max_b64_len = int(settings["max_upload_size_bytes"] * 4 / 3) + 16
    if len(body.content_base64) > max_b64_len:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {settings['max_upload_size_bytes'] // (1024 * 1024)} MB",
        )

    raw_b64 = body.content_base64.strip()
    if "," in raw_b64 and raw_b64.startswith("data:"):
        raw_b64 = raw_b64.split(",", 1)[1]
    try:
        file_bytes = base64.b64decode(raw_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid base64-encoded file content",
        ) from exc

    try:
        safe_name, ext, canonical_mime, sha256_hex = validate_document_upload(
            filename=body.filename,
            content_type=body.content_type,
            content=file_bytes,
            max_size_bytes=settings["max_upload_size_bytes"],
        )
        storage = get_document_storage()
        stored_name = generate_stored_filename(ext)
        storage_key = storage.save(
            customer_id=body.customer_id,
            stored_filename=stored_name,
            content=file_bytes,
        )
        saved = runner.store.create_uploaded_document(
            {
                "customer_id": body.customer_id,
                "loan_id": body.loan_id,
                "request_id": body.request_id,
                "document_category": body.document_category,
                "original_filename": safe_name,
                "stored_filename": stored_name,
                "storage_provider": storage.provider_name,
                "storage_key": storage_key,
                "content_type": canonical_mime,
                "file_size_bytes": len(file_bytes),
                "sha256_hash": sha256_hex,
                "uploaded_by": user.actor_id,
                "uploaded_role": user.role,
                "expiry_date": body.expiry_date,
            }
        )
        if body.request_id:
            runner.store.append_audit_event(
                request_id=body.request_id,
                event_type="document_uploaded",
                actor_id=user.actor_id,
                actor_role=user.role,
                summary=f"Uploaded document '{body.document_category}' ({saved['document_id']}); status=pending verification.",
                payload={
                    "document_id": saved["document_id"],
                    "document_category": body.document_category,
                    "original_filename": safe_name,
                    "file_size_bytes": len(file_bytes),
                    "sha256_hash": sha256_hex,
                    "verification_status": "pending",
                },
            )
        return _doc_row_to_response(saved)
    except DocumentValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        _raise_http_for_error(exc)


@router.get(
    "/documents",
    response_model=List[UploadedDocumentResponse],
    tags=["documents"],
    description="List uploaded documents (customers can only list their own)",
)
def list_documents_route(
    customer_id: Optional[str] = Query(default=None),
    loan_id: Optional[str] = Query(default=None),
    request_id: Optional[str] = Query(default=None),
    verification_status: Optional[str] = Query(default=None),
    runner: LoanWorkflowRunner = Depends(get_workflow_runner),
    user: AuthenticatedUser = Depends(get_current_user),
) -> List[UploadedDocumentResponse]:
    effective_customer = customer_id
    if user.role == "customer":
        if customer_id is not None and customer_id != user.customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customers can only list their own documents",
            )
        effective_customer = user.customer_id
    rows = runner.store.list_uploaded_documents(
        customer_id=effective_customer,
        loan_id=loan_id,
        request_id=request_id,
        verification_status=verification_status,
    )
    return [_doc_row_to_response(r) for r in rows]


@router.get(
    "/documents/{document_id}",
    response_model=UploadedDocumentResponse,
    tags=["documents"],
    description="Retrieve metadata for an uploaded document",
)
def get_document_metadata_route(
    document_id: str,
    runner: LoanWorkflowRunner = Depends(get_workflow_runner),
    user: AuthenticatedUser = Depends(get_current_user),
) -> UploadedDocumentResponse:
    row = runner.store.get_uploaded_document(document_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Document '{document_id}' not found")
    enforce_customer_ownership(user, row["customer_id"])
    return _doc_row_to_response(row)


@router.get(
    "/documents/{document_id}/download",
    tags=["documents"],
    description="Securely download an uploaded document with ownership check and attachment headers",
)
def download_document_route(
    document_id: str,
    runner: LoanWorkflowRunner = Depends(get_workflow_runner),
    user: AuthenticatedUser = Depends(get_current_user),
) -> RawResponse:
    row = runner.store.get_uploaded_document(document_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Document '{document_id}' not found")
    enforce_customer_ownership(user, row["customer_id"])

    storage = get_document_storage()
    try:
        content = storage.read(row["storage_key"])
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document file unavailable") from exc

    return RawResponse(
        content=content,
        media_type=row["content_type"],
        headers={
            "Content-Disposition": f'attachment; filename="{row["original_filename"]}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.post(
    "/documents/{document_id}/verify",
    response_model=UploadedDocumentResponse,
    tags=["documents"],
    description="Employee-only verification workflow for uploaded documents",
)
def verify_document_route(
    document_id: str,
    body: DocumentVerificationRequest,
    runner: LoanWorkflowRunner = Depends(get_workflow_runner),
    user: AuthenticatedUser = Depends(require_roles("loan_servicing_agent", "relationship_manager")),
) -> UploadedDocumentResponse:
    if body.status == "rejected" and not body.notes.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Verification notes are required when rejecting a document",
        )
    updated = runner.store.update_uploaded_document_status(
        document_id=document_id,
        status=body.status,
        verified_by=user.actor_id,
        notes=body.notes.strip(),
    )
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Document '{document_id}' not found")

    if updated.get("request_id"):
        runner.store.append_audit_event(
            request_id=updated["request_id"],
            event_type="document_verified",
            actor_id=user.actor_id,
            actor_role=user.role,
            summary=f"Document {document_id} marked '{body.status}' by {user.actor_id}.",
            payload={
                "document_id": document_id,
                "verification_status": body.status,
                "notes": body.notes.strip(),
            },
        )
    return _doc_row_to_response(updated)


# ---------------------------------------------------------------------------
# Customer Overview, Audit & Health Endpoints
# ---------------------------------------------------------------------------


@router.get(
    "/customers/{customer_id}/overview",
    description="Retrieve customer profile, loans with deterministic EMI, payment history, document submissions, uploaded documents, requests, and notifications",
)
def customer_overview_route(
    customer_id: str,
    runner: LoanWorkflowRunner = Depends(get_workflow_runner),
    user: AuthenticatedUser = Depends(get_current_user),
) -> Dict[str, Any]:
    enforce_customer_ownership(user, customer_id)
    try:
        customer = csv_data_loader.get_customer(customer_id)
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="CSV banking dataset store is temporarily unavailable",
        ) from exc
    if customer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Customer '{customer_id}' was not found",
        )

    raw_loans = csv_data_loader.get_customer_loans(customer_id)
    loans: List[Dict[str, Any]] = []
    all_payments: List[Dict[str, Any]] = []
    loan_progress_by_id: Dict[str, Dict[str, Any]] = {}
    for loan in raw_loans:
        enriched = dict(loan)
        if all(enriched.get(k) is not None for k in ("principal", "annual_rate", "term_months")):
            enriched["calculated_emi"] = loan_data_tool.calculate_emi(
                enriched["principal"],
                enriched["annual_rate"],
                enriched["term_months"],
            )
        else:
            enriched["calculated_emi"] = None

        csv_loan_payments = csv_data_loader.get_payment_history(loan["loan_id"], customer_id=customer_id)
        db_loan_payments = runner.store.list_loan_payments(loan_id=loan["loan_id"], customer_id=customer_id)
        merged_loan_payments = merge_payment_records(csv_loan_payments, db_loan_payments)
        rate_revisions = runner.store.list_rate_revisions(loan["loan_id"])

        progress = compute_authoritative_loan_progress(
            enriched,
            merged_loan_payments,
            rate_revisions=rate_revisions,
        )
        enriched["remaining_balance"] = progress["current_balance"]
        enriched["paid_instalments"] = progress["paid_instalments"]
        enriched["loan_progress"] = progress
        loan_progress_by_id[loan["loan_id"]] = progress

        loans.append(enriched)
        all_payments.extend(progress["payment_history"])

    doc_summary = document_tool.verify_submission(customer_id)
    uploaded_docs = [
        _doc_row_to_response(r).model_dump(mode="json")
        for r in runner.store.list_uploaded_documents(customer_id=customer_id)
    ]
    req_records = runner.store.list_requests(customer_id=customer_id)
    requests_list = [_record_to_loan_response(r, viewer_role=user.role).model_dump(mode="json") for r in req_records]

    # Single batch query instead of N+1 notification lookups
    notifications = runner.store.get_notifications_for_requests([r["request_id"] for r in req_records])

    return {
        "customer": customer,
        "loans": loans,
        "loan_progress_by_id": loan_progress_by_id,
        "payment_history": all_payments,
        "document_summary": doc_summary,
        "uploaded_documents": uploaded_docs,
        "requests": requests_list,
        "notifications": notifications,
    }


@router.get(
    "/requests/{request_id}/audit",
    response_model=List[AuditEventResponse],
    description="Retrieve immutable append-only audit history for a request",
)
def audit_history_route(
    request_id: str,
    runner: LoanWorkflowRunner = Depends(get_workflow_runner),
    user: AuthenticatedUser = Depends(require_roles("loan_servicing_agent", "relationship_manager")),
) -> List[AuditEventResponse]:
    try:
        runner.store.get_request(request_id)
    except Exception as exc:
        _raise_http_for_error(exc)
    events = runner.store.get_audit_events(request_id)
    return [AuditEventResponse(**ev) for ev in events]


def _collect_readiness(runner: LoanWorkflowRunner) -> Dict[str, Any]:
    sqlite_ok = False
    sqlite_err = None
    schema_version = None
    try:
        sqlite_ok = runner.store.check_health()
        schema_version = runner.store.get_schema_version()
    except Exception as exc:
        sqlite_err = type(exc).__name__

    rag_ok = False
    rag_chunks = 0
    try:
        rag_stats = vector_store.get_chunk_stats()
        rag_chunks = int(rag_stats.get("total_chunks", 0))
        rag_ok = rag_chunks > 0
    except Exception:
        rag_ok = False

    csv_ok = False
    csv_counts: Dict[str, int] = {}
    try:
        csv_report = csv_data_loader.validate_csv_datasets()
        csv_ok = bool(csv_report.get("valid"))
        csv_counts = dict(csv_report.get("counts") or {})
    except Exception:
        csv_ok = False

    payload: Dict[str, Any] = {
        "sqlite_ready": sqlite_ok,
        "sqlite_error": sqlite_err,
        "schema_version": schema_version,
        "rag_ready": rag_ok,
        "rag_chunks": rag_chunks,
        "csv_ready": csv_ok,
        "csv_counts": csv_counts,
    }
    if get_app_env() != "production":
        payload["workflow_db"] = str(runner.db_path)
    return payload


@router.get("/health", status_code=200, description="Health and dependency status endpoint")
def health_check(request: Request) -> dict:
    """Report service, SQLite persistence, CSV, and policy RAG health."""
    runner = get_workflow_runner(request)
    info = _collect_readiness(runner)
    overall = "ok" if (info["sqlite_ready"] and info["rag_ready"]) else "degraded"
    return {
        "status": overall,
        "service": "Autonomous Loan Servicing System Backend",
        "version": "2.0.0",
        **info,
    }


@router.get("/ready", status_code=200, description="Readiness probe verifying SQLite and ChromaDB")
def readiness_check(request: Request) -> dict:
    """Return 200 only when both SQLite workflow DB and ChromaDB policy index are ready."""
    runner = get_workflow_runner(request)
    info = _collect_readiness(runner)
    if not (info["sqlite_ready"] and info["rag_ready"]):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "not_ready", **info},
        )
    return {"status": "ready", **info}
