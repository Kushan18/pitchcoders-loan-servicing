from __future__ import annotations

import datetime
import sqlite3
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status

from backend.app.core.auth import (
    AuthenticatedUser,
    enforce_customer_ownership,
    get_current_user,
    require_roles,
)
from backend.app.rag import vector_store
from backend.app.schemas.loan_request import LoanRequest
from backend.app.schemas.loan_response import LoanResponse
from backend.app.schemas.workflow_actions import (
    AuditEventResponse,
    ClarificationSubmitRequest,
    LSAReviewRequest,
    NotificationResponse,
    RMDecisionRequest,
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
    if isinstance(exc, (InvalidApprovalActionError, ClarificationError, ValueError)):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if isinstance(exc, (sqlite3.Error, PersistenceError)):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Workflow persistence store is temporarily unavailable",
        ) from exc
    raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc


def _parse_iso_dt(value: Any) -> Optional[datetime.datetime]:
    if isinstance(value, datetime.datetime):
        return value
    if isinstance(value, str) and value:
        return datetime.datetime.fromisoformat(value)
    return None


def _record_to_loan_response(record: Dict[str, Any]) -> LoanResponse:
    state = record["state"]
    current_status = record["status"]
    status_history = state.get("status_history") or []
    audit_summary = f"{len(status_history)} status transition(s)" if status_history else None
    return LoanResponse(
        request_id=record["request_id"],
        status=current_status,
        current_step=_STEP_MAP.get(current_status, current_status),
        created_at=_parse_iso_dt(record["created_at"]) or datetime.datetime.now(datetime.timezone.utc),
        error=state.get("last_error"),
        recommendation=state.get("recommendation") or None,
        explanation=state.get("explanation") or None,
        explainability=state.get("explainability") or None,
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
        policy_findings=state.get("policy_findings") or [],
        calculation_results=state.get("calculation_results") or {},
        document_checklist=state.get("document_status") or {},
        customer_profile=state.get("customer_profile"),
        loan_details=state.get("loan_details"),
        payment_history=state.get("payment_history") or [],
        missing_information=state.get("missing_information") or [],
        clarification_prompt=state.get("clarification_prompt"),
        decision=state.get("decision"),
        feedback=state.get("feedback"),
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


@router.post(
    "/requests",
    response_model=LoanResponse,
    status_code=201,
    description="Submit a new loan servicing request and start the LangGraph investigation workflow",
)
async def submit_request(
    request: LoanRequest,
    runner: LoanWorkflowRunner = Depends(get_workflow_runner),
    user: AuthenticatedUser = Depends(get_current_user),
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
) -> LoanResponse:
    enforce_customer_ownership(user, request.customer_id)
    ctx_dict = request.context.model_dump(exclude_none=True) if request.context is not None else None
    requested_loan_id = ctx_dict.get("loan_id") if ctx_dict else None
    _validate_customer_loan_ownership(request.customer_id, requested_loan_id, runner)
    try:
        record, _ = runner.start_request(
            customer_id=request.customer_id,
            request_type=request.request_type,
            context=ctx_dict,
            idempotency_key=idempotency_key,
            actor_id=user.actor_id,
            actor_role=user.role,
        )
        return _record_to_loan_response(record)
    except Exception as exc:
        _raise_http_for_error(exc)


@router.get(
    "/requests",
    response_model=List[LoanResponse],
    description="List loan servicing requests (customers see only their own)",
)
async def list_requests(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    customer_id: Optional[str] = Query(default=None),
    review_stage: Optional[str] = Query(default=None),
    request_type: Optional[str] = Query(default=None),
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

    records = runner.store.list_requests(
        customer_id=effective_customer,
        status=status_filter,
        review_stage=review_stage,
        request_type=request_type,
    )
    return [_record_to_loan_response(r) for r in records]


@router.get(
    "/requests/{request_id}",
    response_model=LoanResponse,
    description="Get request status, investigation findings, and current state",
)
async def get_request(
    request_id: str,
    runner: LoanWorkflowRunner = Depends(get_workflow_runner),
    user: AuthenticatedUser = Depends(get_current_user),
) -> LoanResponse:
    try:
        record = runner.store.get_request(request_id)
    except Exception as exc:
        _raise_http_for_error(exc)
    enforce_customer_ownership(user, record["customer_id"])
    return _record_to_loan_response(record)


@router.post(
    "/requests/{request_id}/clarify",
    response_model=LoanResponse,
    description="Submit customer clarification and resume the workflow",
)
async def submit_clarification_route(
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
        return _record_to_loan_response(updated)
    except HTTPException:
        raise
    except Exception as exc:
        _raise_http_for_error(exc)


@router.get(
    "/requests/{request_id}/notifications",
    response_model=List[NotificationResponse],
    description="Retrieve customer notifications for a request",
)
async def get_notifications_route(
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
    description="Retrieve pending employee review queue",
)
async def employee_queue_route(
    include_awaiting_info: bool = Query(default=True),
    runner: LoanWorkflowRunner = Depends(get_workflow_runner),
    user: AuthenticatedUser = Depends(require_roles("loan_servicing_agent", "relationship_manager")),
) -> List[LoanResponse]:
    records = get_employee_queue(runner.store, include_awaiting_info=include_awaiting_info)
    return [_record_to_loan_response(r) for r in records]


@router.post(
    "/requests/{request_id}/review",
    response_model=LoanResponse,
    description="Record mandatory Loan Servicing Agent review before RM decision",
)
async def lsa_review_route(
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
        return _record_to_loan_response(updated)
    except Exception as exc:
        _raise_http_for_error(exc)


@router.post(
    "/requests/{request_id}/decision",
    response_model=LoanResponse,
    description="Record Relationship Manager final approval or rejection after mandatory LSA review",
)
async def rm_decision_route(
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
        return _record_to_loan_response(updated)
    except Exception as exc:
        _raise_http_for_error(exc)


@router.get(
    "/customers/{customer_id}/overview",
    description="Retrieve customer profile, loans with deterministic EMI, payment history, document submissions, requests, and notifications",
)
async def customer_overview_route(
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
        loans.append(enriched)
        all_payments.extend(
            csv_data_loader.get_payment_history(loan["loan_id"], customer_id=customer_id)
        )

    doc_summary = document_tool.verify_submission(customer_id)
    req_records = runner.store.list_requests(customer_id=customer_id)
    requests_list = [_record_to_loan_response(r).model_dump(mode="json") for r in req_records]

    notifications: List[Dict[str, Any]] = []
    for r in req_records:
        notifications.extend(runner.store.get_notifications(r["request_id"]))
    notifications.sort(key=lambda item: item.get("created_at") or "", reverse=True)

    return {
        "customer": customer,
        "loans": loans,
        "payment_history": all_payments,
        "document_summary": doc_summary,
        "requests": requests_list,
        "notifications": notifications,
    }


@router.get(
    "/requests/{request_id}/audit",
    response_model=List[AuditEventResponse],
    description="Retrieve immutable append-only audit history for a request",
)
async def audit_history_route(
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
    try:
        sqlite_ok = runner.store.check_health()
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

    return {
        "sqlite_ready": sqlite_ok,
        "sqlite_error": sqlite_err,
        "rag_ready": rag_ok,
        "rag_chunks": rag_chunks,
        "csv_ready": csv_ok,
        "csv_counts": csv_counts,
        "workflow_db": str(runner.db_path),
    }


@router.get("/health", status_code=200, description="Health and dependency status endpoint")
async def health_check(request: Request) -> dict:
    """Report service, SQLite persistence, and policy RAG health."""
    runner = get_workflow_runner(request)
    info = _collect_readiness(runner)
    overall = "ok" if (info["sqlite_ready"] and info["rag_ready"]) else "degraded"
    return {
        "status": overall,
        "service": "Autonomous Loan Servicing System Backend",
        "version": "Group 4 – Workflow & HITL",
        **info,
    }


@router.get("/ready", status_code=200, description="Readiness probe verifying SQLite and ChromaDB")
async def readiness_check(request: Request) -> dict:
    """Return 200 only when both SQLite workflow DB and ChromaDB policy index are ready."""
    runner = get_workflow_runner(request)
    info = _collect_readiness(runner)
    if not (info["sqlite_ready"] and info["rag_ready"]):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "not_ready", **info},
        )
    return {"status": "ready", **info}
