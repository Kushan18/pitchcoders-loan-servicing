from __future__ import annotations

import inspect
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from backend.app.agents import (
    account_investigator,
    eligibility_document_agent,
    policy_agent,
    supervisor,
)
from backend.app.core.llm_client import get_llm_client, validate_narrative_summary
from backend.app.schemas.workflow_actions import ClarificationResponsePayload
from backend.app.tools.approval_tool import (
    ALLOWED_LSA_ACTIONS,
    ALLOWED_RM_DECISIONS,
    AuthorizationActionError,
    InvalidApprovalActionError,
    ReviewPrerequisiteError,
    validate_rm_separation_of_duty,
)
from backend.app.workflows.persistence import (
    DEFAULT_WORKFLOW_DB_PATH,
    WorkflowStore,
    get_sqlite_saver,
)
from backend.app.workflows.state import (
    ReviewStage,
    StateStatus,
    WorkflowState,
    create_state,
    update_status,
)

MAX_TOOL_ATTEMPTS = 3

POLICY_QUERY_MAP = {
    "payment_change": "Why did my loan payment EMI change? payment change explanation documentary evidence",
    "payment_deferral": "Can I defer my next monthly EMI payment? deferral conditions",
    "payment_date_change": "Can I change my payment due date? payment date change conditions",
    "loan_modification": "Am I eligible for a loan modification? loan modification eligibility",
    "documents_needed": "What documents do I need to submit? document categories",
}


class ClarificationError(Exception):
    """Raised when customer clarification submission is invalid or unexpected."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _status_value(status: Any) -> str:
    return status.value if isinstance(status, StateStatus) else str(status)


def _merge_clarification_into_loan_fixture(
    supplied_loan: Optional[Dict[str, Any]],
    clarification_response: Any,
) -> Optional[Dict[str, Any]]:
    """Apply only allowlisted customer clarification fields onto DI test loan fixtures."""
    if not isinstance(supplied_loan, dict):
        return None
    merged = dict(supplied_loan)
    clar = clarification_response if isinstance(clarification_response, dict) else {}
    for k in ("requested_new_date", "request_date"):
        if k in clar and clar[k] is not None:
            merged[k] = clar[k]
    return merged


class LoanWorkflowRunner:
    """LangGraph orchestrator coordinating the 4 agents, retries, clarification, and HITL."""

    def __init__(
        self,
        db_path: Optional[Path] = None,
        investigate_fn: Optional[Callable[..., Dict[str, Any]]] = None,
        policy_fn: Optional[Callable[..., Dict[str, Any]]] = None,
        eligibility_fn: Optional[Callable[..., Dict[str, Any]]] = None,
        retry_backoff_base_seconds: float = 0.05,
        enable_llm_summary: Optional[bool] = None,
        llm_client: Optional[Any] = None,
        test_fixtures: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.db_path = Path(db_path) if db_path else DEFAULT_WORKFLOW_DB_PATH
        self.store = WorkflowStore(self.db_path)
        self._investigate_fn = investigate_fn or account_investigator.investigate_request
        self._policy_fn = policy_fn or policy_agent.retrieve_policy
        self._eligibility_fn = eligibility_fn or eligibility_document_agent.assess_eligibility
        self.retry_backoff_base_seconds = max(0.0, float(retry_backoff_base_seconds))
        if enable_llm_summary is None:
            self.enable_llm_summary = os.getenv("ENABLE_LLM_SUMMARY", "false").strip().lower() == "true"
        else:
            self.enable_llm_summary = bool(enable_llm_summary)
        self._llm_client = llm_client
        # Test fixtures may be supplied ONLY via explicit constructor dependency injection, never API context.
        self._test_fixtures = dict(test_fixtures) if isinstance(test_fixtures, dict) else None

    def has_injected_loan_fixture(self, customer_id: str, loan_id: str) -> bool:
        """Check whether an explicit DI test fixture owns the specified (customer_id, loan_id)."""
        if not self._test_fixtures:
            return False
        loan_data = self._test_fixtures.get("loan_data")
        if not isinstance(loan_data, dict):
            return False
        fix_loan_id = loan_data.get("loan_id") or self._test_fixtures.get("loan_id")
        fix_cust_id = loan_data.get("customer_id") or self._test_fixtures.get("customer_id")
        if fix_loan_id and fix_loan_id != loan_id:
            return False
        if fix_cust_id and fix_cust_id != customer_id:
            return False
        return bool(fix_loan_id)

    def _get_injected_test_fixtures(
        self, state: Dict[str, Any]
    ) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]], Optional[List[Dict[str, Any]]]]:
        if not self._test_fixtures:
            return None, None, None
        supplied_loan = _merge_clarification_into_loan_fixture(
            self._test_fixtures.get("loan_data"),
            state.get("clarification_response"),
        )
        raw_cust = self._test_fixtures.get("customer_data")
        supplied_customer = dict(raw_cust) if isinstance(raw_cust, dict) else None
        raw_hist = self._test_fixtures.get("payment_history")
        supplied_history = list(raw_hist) if isinstance(raw_hist, list) else None
        return supplied_loan, supplied_customer, supplied_history

    def _record_stage_audit(
        self,
        request_id: str,
        *,
        event_type: str,
        actor_id: str,
        actor_role: str,
        summary: str,
        from_status: Optional[str] = None,
        to_status: Optional[str] = None,
        payload: Optional[Dict[str, Any]] = None,
        idempotency_key: Optional[str] = None,
    ) -> None:
        self.store.append_audit_event(
            request_id=request_id,
            event_type=event_type,
            actor_id=actor_id,
            actor_role=actor_role,
            summary=summary,
            from_status=from_status,
            to_status=to_status,
            payload=payload,
            idempotency_key=idempotency_key,
        )

    def _run_with_retries(
        self,
        request_id: str,
        stage_name: str,
        cycle: int,
        fn: Callable[[], Dict[str, Any]],
    ) -> Tuple[Optional[Dict[str, Any]], int, Optional[str]]:
        """Execute a tool/agent step with up to MAX_TOOL_ATTEMPTS and exponential backoff."""
        last_err: Optional[str] = None
        for attempt in range(1, MAX_TOOL_ATTEMPTS + 1):
            try:
                return fn(), attempt - 1, None
            except Exception as exc:
                last_err = f"{type(exc).__name__}: {exc}"
                backoff = (
                    self.retry_backoff_base_seconds * (2 ** (attempt - 1))
                    if attempt < MAX_TOOL_ATTEMPTS
                    else 0.0
                )
                self._record_stage_audit(
                    request_id,
                    event_type="tool_error",
                    actor_id=stage_name,
                    actor_role="agent",
                    summary=f"{stage_name} failed on attempt {attempt}/{MAX_TOOL_ATTEMPTS}: {last_err}",
                    payload={
                        "stage": stage_name,
                        "attempt": attempt,
                        "backoff_seconds": backoff,
                        "error": last_err,
                    },
                    idempotency_key=f"tool_error:{request_id}:{stage_name}:c{cycle}:a{attempt}",
                )
                if backoff > 0:
                    time.sleep(backoff)
        return None, MAX_TOOL_ATTEMPTS, last_err

    def _build_graph(self, checkpointer: Any):
        graph = StateGraph(WorkflowState)

        def supervisor_intake_node(state: WorkflowState) -> Dict[str, Any]:
            req_id = state.get("request_id", "")
            customer_id = state.get("customer_id", "")
            request_type = state.get("request_type", "")
            context = dict(state.get("context") or {})
            cycle = int(state.get("investigation_cycle") or 1)
            completed = list(state.get("completed_stages") or [])

            # Validate request_type deterministically via Supervisor Agent
            classified, error_msg = supervisor.classify_request(request_type, customer_id, context=context)
            prepared = supervisor.prepare_investigation({**state, **classified, "request_id": req_id})

            # Preserve existing status_history if already beyond submitted
            existing_history = list(state.get("status_history") or [])
            if existing_history and len(prepared.get("status_history") or []) <= len(existing_history):
                prepared["status_history"] = existing_history

            loan_id = state.get("loan_id") or (context.get("loan_id") if isinstance(context, dict) else None)
            missing_info = list(dict.fromkeys([*(prepared.get("missing_information") or [])]))

            if "supervisor_intake" not in completed:
                completed.append("supervisor_intake")

            self._record_stage_audit(
                req_id,
                event_type="agent_finding",
                actor_id="supervisor",
                actor_role="agent",
                from_status=_status_value(state.get("status", StateStatus.SUBMITTED)),
                to_status=_status_value(prepared.get("status", StateStatus.UNDER_INVESTIGATION)),
                summary=f"Supervisor classified request '{request_type}' (cycle {cycle}).",
                payload={"missing_information": missing_info, "error": error_msg},
                idempotency_key=f"stage:supervisor_intake:{req_id}:c{cycle}",
            )

            updates: Dict[str, Any] = {
                "customer_id": prepared["customer_id"],
                "loan_id": loan_id,
                "status": prepared["status"],
                "status_history": prepared["status_history"],
                "missing_information": missing_info,
                "completed_stages": completed,
                "investigation_cycle": cycle,
            }
            if error_msg:
                updates["clarification_prompt"] = "Please provide your valid customer_id to continue."
            return updates

        def route_after_supervisor(state: WorkflowState) -> str:
            cust = state.get("customer_id") or ""
            if not isinstance(cust, str) or not cust.strip():
                return "clarification_gate"
            return "account_investigation"

        def account_investigation_node(state: WorkflowState) -> Dict[str, Any]:
            req_id = state["request_id"]
            request_type = state["request_type"]
            customer_id = state["customer_id"]
            loan_id = state.get("loan_id")
            cycle = int(state.get("investigation_cycle") or 1)
            completed = list(state.get("completed_stages") or [])

            supplied_loan, supplied_customer, supplied_history = self._get_injected_test_fixtures(state)

            def _call() -> Dict[str, Any]:
                if supplied_loan is not None or supplied_customer is not None or supplied_history is not None:
                    return self._investigate_fn(
                        request_type,
                        customer_id,
                        loan_id=loan_id,
                        supplied_loan_data=supplied_loan,
                        supplied_customer_data=supplied_customer,
                        supplied_payment_history=supplied_history,
                    )
                return self._investigate_fn(request_type, customer_id, loan_id=loan_id)

            res, retries_used, err = self._run_with_retries(req_id, "account_investigator", cycle, _call)
            if err is not None or res is None:
                missing = list(dict.fromkeys([*(state.get("missing_information") or []), f"account_investigator failed after {MAX_TOOL_ATTEMPTS} attempts: {err}"]))
                return {
                    "retry_count": MAX_TOOL_ATTEMPTS,
                    "last_error": err,
                    "escalation_required": True,
                    "eligibility_status": "cannot_determine",
                    "missing_information": missing,
                }

            calc_results = {
                "calculated_emi": res.get("calculated_emi"),
                "emi_valid": res.get("emi_valid"),
                "payment_comparison": res.get("payment_comparison"),
                "payment_change_analysis": res.get("payment_change_analysis"),
                "payment_summary": res.get("payment_summary"),
                "integration_status": res.get("integration_status"),
            }
            missing = list(dict.fromkeys([*(state.get("missing_information") or []), *(res.get("missing_information") or [])]))
            resolved_loan_id = res.get("loan_id") or loan_id
            if resolved_loan_id:
                missing = [m for m in missing if m != "loan_id: loan identifier not provided in request context"]
            if "account_investigation" not in completed:
                completed.append("account_investigation")

            self._record_stage_audit(
                req_id,
                event_type="agent_finding",
                actor_id="account_investigator",
                actor_role="agent",
                summary=f"Account Investigator completed (integration_status={res.get('integration_status')}).",
                payload={
                    "integration_status": res.get("integration_status"),
                    "calculation_results": calc_results,
                    "evidence": res.get("evidence", []),
                    "missing_information": res.get("missing_information", []),
                },
                idempotency_key=f"stage:account_investigation:{req_id}:c{cycle}",
            )

            return {
                "loan_id": resolved_loan_id,
                "customer_profile": res.get("customer_profile"),
                "loan_details": res.get("loan_details"),
                "payment_history": res.get("payment_history") or [],
                "calculation_results": calc_results,
                "missing_information": missing,
                "retry_count": retries_used,
                "last_error": None,
                "investigation_completed": True,
                "completed_stages": completed,
            }

        def route_after_account_investigation(state: WorkflowState) -> str:
            if state.get("last_error"):
                return "build_recommendation"
            return "policy_research"

        def policy_research_node(state: WorkflowState) -> Dict[str, Any]:
            req_id = state["request_id"]
            request_type = state["request_type"]
            completed = list(state.get("completed_stages") or [])
            cycle = int(state.get("investigation_cycle") or 1)

            # Avoid repeating Policy RAG or duplicating policy audit events on clarification resume
            if "policy_research" in completed and state.get("policy_findings") is not None:
                return {}

            query = POLICY_QUERY_MAP.get(request_type, f"{request_type} policy requirements")

            res, retries_used, err = self._run_with_retries(
                req_id,
                "policy_agent",
                cycle,
                lambda: self._policy_fn(query=query, request_type=request_type),
            )
            if err is not None or res is None:
                missing = list(dict.fromkeys([*(state.get("missing_information") or []), f"policy_agent failed: {err}"]))
                return {
                    "policy_findings": [],
                    "escalation_required": True,
                    "eligibility_status": "cannot_determine",
                    "last_error": err,
                    "retry_count": MAX_TOOL_ATTEMPTS,
                    "missing_information": missing,
                }

            passages = res.get("passages") or []
            no_evidence = bool(res.get("no_evidence")) or bool(res.get("escalation_required")) or not passages
            missing = list(state.get("missing_information") or [])
            if no_evidence:
                missing = list(dict.fromkeys([*missing, "Relevant policy evidence unavailable; escalate for manual policy review."]))

            if "policy_research" not in completed:
                completed.append("policy_research")

            self._record_stage_audit(
                req_id,
                event_type="policy_citation",
                actor_id="policy_agent",
                actor_role="agent",
                summary=f"Policy Agent retrieved {len(passages)} passage(s); no_evidence={no_evidence}.",
                payload={
                    "query": query,
                    "no_evidence": no_evidence,
                    "references": res.get("references", []),
                    "passages": passages,
                },
                idempotency_key=f"stage:policy_research:{req_id}",
            )

            return {
                "policy_findings": passages,
                "escalation_required": bool(state.get("escalation_required")) or no_evidence,
                "eligibility_status": "cannot_determine" if no_evidence else state.get("eligibility_status"),
                "missing_information": missing,
                "completed_stages": completed,
                "retry_count": retries_used,
            }

        def route_after_policy(state: WorkflowState) -> str:
            if state.get("escalation_required") or not state.get("policy_findings"):
                return "build_recommendation"
            return "eligibility_assessment"

        def eligibility_assessment_node(state: WorkflowState) -> Dict[str, Any]:
            req_id = state["request_id"]
            request_type = state["request_type"]
            customer_id = state["customer_id"]
            loan_id = state.get("loan_id")
            cycle = int(state.get("investigation_cycle") or 1)
            completed = list(state.get("completed_stages") or [])
            supplied_loan, _, _ = self._get_injected_test_fixtures(state)

            def _call() -> Dict[str, Any]:
                kwargs: Dict[str, Any] = {"loan_id": loan_id}
                try:
                    sig_params = inspect.signature(self._eligibility_fn).parameters
                    if "request_context" in sig_params:
                        kwargs["request_context"] = state.get("context")
                    if "supplied_policy_evidence" in sig_params and state.get("policy_findings"):
                        kwargs["supplied_policy_evidence"] = {
                            "passages": list(state.get("policy_findings") or []),
                            "no_evidence": False,
                            "escalation_required": False,
                        }
                    if "supplied_investigation" in sig_params and (
                        bool(state.get("investigation_completed")) or "account_investigation" in completed
                    ):
                        kwargs["supplied_investigation"] = {
                            "request_type": request_type,
                            "customer_id": customer_id,
                            "loan_id": loan_id,
                            "customer_profile": state.get("customer_profile"),
                            "loan_details": state.get("loan_details"),
                            "payment_history": state.get("payment_history") or [],
                            "missing_information": state.get("missing_information") or [],
                        }
                except (TypeError, ValueError):
                    pass
                if supplied_loan is not None:
                    kwargs["supplied_loan_data"] = supplied_loan
                return self._eligibility_fn(
                    request_type,
                    customer_id,
                    **kwargs,
                )

            res, retries_used, err = self._run_with_retries(req_id, "eligibility_document_agent", cycle, _call)
            if err is not None or res is None:
                missing = list(dict.fromkeys([*(state.get("missing_information") or []), f"eligibility_document_agent failed: {err}"]))
                return {
                    "eligibility_status": "cannot_determine",
                    "escalation_required": True,
                    "last_error": err,
                    "retry_count": MAX_TOOL_ATTEMPTS,
                    "missing_information": missing,
                }

            missing = list(dict.fromkeys([*(state.get("missing_information") or []), *(res.get("missing_information") or [])]))
            if "eligibility_assessment" not in completed:
                completed.append("eligibility_assessment")

            eligibility_conditions = {
                "met": res.get("met_conditions", []),
                "unmet": res.get("unmet_conditions", []),
                "unknown": res.get("unknown_conditions", []),
            }

            self._record_stage_audit(
                req_id,
                event_type="agent_finding",
                actor_id="eligibility_document_agent",
                actor_role="agent",
                summary=f"Eligibility assessment completed: status={res.get('eligibility_status')}.",
                payload={
                    "eligibility_status": res.get("eligibility_status"),
                    "met_conditions": res.get("met_conditions", []),
                    "unmet_conditions": res.get("unmet_conditions", []),
                    "unknown_conditions": res.get("unknown_conditions", []),
                    "informational_findings": res.get("informational_findings", []),
                    "document_checklist": res.get("document_checklist", {}),
                    "escalation_required": res.get("escalation_required", False),
                },
                idempotency_key=f"stage:eligibility_assessment:{req_id}:c{cycle}",
            )

            return {
                "eligibility_status": res.get("eligibility_status"),
                "eligibility_conditions": eligibility_conditions,
                "unknown_conditions": res.get("unknown_conditions", []),
                "informational_findings": res.get("informational_findings", []),
                "document_status": res.get("document_checklist", {}),
                "missing_information": missing,
                "escalation_required": bool(state.get("escalation_required")) or bool(res.get("escalation_required")),
                "explanation": res.get("explanation", ""),
                "completed_stages": completed,
                "retry_count": retries_used,
            }

        def build_recommendation_node(state: WorkflowState) -> Dict[str, Any]:
            req_id = state["request_id"]
            request_type = state["request_type"]
            cycle = int(state.get("investigation_cycle") or 1)
            elig_status = state.get("eligibility_status") or "cannot_determine"
            escalate = bool(state.get("escalation_required"))
            missing = list(state.get("missing_information") or [])
            policy_findings = list(state.get("policy_findings") or [])
            calc_results = state.get("calculation_results") or {}
            last_error = state.get("last_error")

            if last_error:
                recommendation = (
                    "RECOMMEND HUMAN ESCALATION: Investigation encountered a tool failure "
                    f"after {MAX_TOOL_ATTEMPTS} attempts ({last_error}). Do not auto-decide."
                )
            elif escalate or not policy_findings:
                recommendation = (
                    "RECOMMEND MANUAL POLICY ESCALATION: Verifiable policy evidence was insufficient or missing. "
                    "Forward to Loan Servicing Agent and Relationship Manager."
                )
            elif elig_status == "eligible":
                recommendation = (
                    f"RECOMMEND APPROVAL REVIEW: All assessed policy conditions for '{request_type}' are met "
                    "based on supplied evidence. Awaiting mandatory LSA review and RM final decision."
                )
            elif elig_status == "ineligible":
                recommendation = (
                    f"RECOMMEND REJECTION REVIEW: One or more policy conditions for '{request_type}' are unmet. "
                    "Awaiting mandatory LSA review and RM final decision."
                )
            else:
                recommendation = (
                    f"CANNOT_DETERMINE — RECOMMEND HUMAN REVIEW / CLARIFICATION: Required evidence for '{request_type}' "
                    "is incomplete or requires customer clarification. Awaiting mandatory LSA review and RM final decision."
                )

            citations_str = ", ".join(
                f"{p.get('filename', 'unknown')} p.{p.get('page', '?')}"
                for p in policy_findings
            ) or "none"

            explanation_parts = [state.get("explanation") or ""]
            if calc_results.get("calculated_emi") is not None:
                explanation_parts.append(f"Calculated EMI: {calc_results['calculated_emi']}.")
            explanation_parts.append(f"Policy citations: {citations_str}.")
            if missing:
                explanation_parts.append("Missing/pending data: " + "; ".join(missing) + ".")
            explanation_parts.append("AI provides recommendations only; authorized human employees retain final decision authority.")
            full_explanation = " ".join(part.strip() for part in explanation_parts if part and part.strip())

            elig_conditions = state.get("eligibility_conditions") or {}
            ai_summary: Optional[str] = None
            ai_summary_status = "disabled"
            if self.enable_llm_summary:
                try:
                    client = self._llm_client or get_llm_client()
                    prompt_text = (
                        f"Summarize this loan servicing investigation in 2 concise sentences without "
                        f"inventing figures or approving/rejecting: request_type={request_type}, "
                        f"eligibility_status={elig_status}, recommendation={recommendation}, "
                        f"citations={citations_str}."
                    )
                    raw_summary = client.generate(
                        prompt_text,
                        system="You are an assistant summarizing verified loan servicing evidence. Never approve or reject.",
                        timeout=2.0,
                    )
                    ai_summary = validate_narrative_summary(raw_summary)
                    ai_summary_status = "generated" if ai_summary else "rejected_by_guardrail"
                except Exception as exc:
                    ai_summary = None
                    ai_summary_status = f"gateway_unavailable ({type(exc).__name__})"

            explainability = {
                "verified_facts": {
                    "customer_id": state.get("customer_id"),
                    "loan_id": state.get("loan_id"),
                    "request_type": request_type,
                    "integration_status": calc_results.get("integration_status"),
                    "met_conditions": [c.get("rule") for c in (elig_conditions.get("met") or [])],
                    "unmet_conditions": [c.get("rule") for c in (elig_conditions.get("unmet") or [])],
                },
                "deterministic_calculations": calc_results,
                "policy_evidence": [
                    {
                        "filename": p.get("filename"),
                        "page": p.get("page"),
                        "distance": p.get("distance"),
                        "excerpt": (p.get("text") or "")[:240],
                        "is_fictional_demo_policy": True,
                    }
                    for p in policy_findings
                ],
                "policy_disclaimer": "Policy citations originate from fictional demonstration PDFs and do not represent actual banking regulations.",
                "unknown_information": {
                    "unknown_conditions": [c.get("rule") for c in (state.get("unknown_conditions") or [])],
                    "missing_information": missing,
                },
                "ai_narrative_summary": ai_summary,
                "ai_summary_status": ai_summary_status,
                "human_decision_authority": (
                    "Mandatory Loan Servicing Agent review followed by Relationship Manager final decision required."
                ),
            }

            updated = update_status(dict(state), StateStatus.AWAITING_APPROVAL, actor="workflow")
            completed = list(state.get("completed_stages") or [])
            if "build_recommendation" not in completed:
                completed.append("build_recommendation")

            self._record_stage_audit(
                req_id,
                event_type="recommendation",
                actor_id="workflow",
                actor_role="system",
                from_status=_status_value(state.get("status")),
                to_status=StateStatus.AWAITING_APPROVAL.value,
                summary=recommendation,
                payload={
                    "eligibility_status": elig_status,
                    "escalation_required": escalate,
                    "policy_citations": citations_str,
                    "calculation_results": calc_results,
                    "ai_summary_status": ai_summary_status,
                },
                idempotency_key=f"stage:build_recommendation:{req_id}:c{cycle}",
            )

            return {
                "eligibility_status": elig_status,
                "recommendation": recommendation,
                "explanation": full_explanation,
                "explainability": explainability,
                "status": StateStatus.AWAITING_APPROVAL,
                "status_history": updated["status_history"],
                "review_stage": ReviewStage.PENDING_LSA_REVIEW.value,
                "lsa_review": None,
                "completed_stages": completed,
            }

        def clarification_gate_node(state: WorkflowState) -> Dict[str, Any]:
            req_id = state["request_id"]
            prompt = state.get("clarification_prompt") or "Additional customer information is required to continue."
            missing = list(state.get("missing_information") or [])
            cur_status = _status_value(state.get("status", StateStatus.SUBMITTED))

            paused_state = dict(state)
            if cur_status != StateStatus.AWAITING_INFO.value:
                update_status(paused_state, StateStatus.AWAITING_INFO, actor="workflow")

            response = interrupt({
                "type": "customer_clarification",
                "request_id": req_id,
                "prompt": prompt,
                "missing_information": missing,
            })

            try:
                validated = ClarificationResponsePayload.model_validate(response)
            except Exception as exc:
                raise ClarificationError(f"Invalid clarification response: {exc}") from exc

            clean_response = validated.model_dump(exclude_none=True)
            merged_ctx = dict(state.get("context") or {})
            for key in ("customer_response", "loan_id", "requested_new_date", "request_date"):
                if key in clean_response:
                    merged_ctx[key] = clean_response[key]

            resumed_cust = str(state.get("customer_id") or "").strip()
            if not resumed_cust:
                raise ClarificationError("customer_id remains empty after clarification")

            resumed_loan_id = clean_response.get("loan_id") or state.get("loan_id")
            next_cycle = int(state.get("investigation_cycle") or 1) + 1
            resumed_state = update_status(dict(paused_state), StateStatus.UNDER_INVESTIGATION, actor=resumed_cust)

            # Decide resume target without unnecessarily re-running supervisor if customer_id was already valid
            had_customer = bool((state.get("customer_id") or "").strip())
            resume_stage = "account_investigation" if had_customer else "supervisor_intake"

            return {
                "customer_id": resumed_cust,
                "loan_id": resumed_loan_id,
                "context": merged_ctx,
                "clarification_response": clean_response,
                "clarification_prompt": None,
                "status": StateStatus.UNDER_INVESTIGATION,
                "status_history": resumed_state["status_history"],
                "investigation_cycle": next_cycle,
                "resume_target": resume_stage,
            }

        def route_after_clarification(state: WorkflowState) -> str:
            return state.get("resume_target") or "account_investigation"

        def lsa_review_gate_node(state: WorkflowState) -> Dict[str, Any]:
            req_id = state["request_id"]
            payload = interrupt({
                "type": "lsa_review",
                "request_id": req_id,
                "review_stage": ReviewStage.PENDING_LSA_REVIEW.value,
                "recommendation": state.get("recommendation", ""),
                "eligibility_status": state.get("eligibility_status"),
            })

            if not isinstance(payload, dict):
                raise InvalidApprovalActionError("LSA review payload must be a dict")
            role = payload.get("role")
            if role != "loan_servicing_agent":
                raise AuthorizationActionError(f"Role '{role}' cannot perform Loan Servicing Agent review")
            action = payload.get("action", "complete_review")
            if action not in ALLOWED_LSA_ACTIONS:
                raise InvalidApprovalActionError(f"Invalid LSA action '{action}'")

            reviewer_id = str(payload.get("actor_id") or "").strip()
            if not reviewer_id:
                raise InvalidApprovalActionError("reviewer_id is required")
            notes = str(payload.get("notes") or "").strip()
            now_iso = _utc_now_iso()

            if action == "clarify":
                prompt = str(payload.get("clarification_prompt") or notes).strip()
                if not prompt:
                    raise InvalidApprovalActionError("clarification_prompt is required")
                return {
                    "lsa_review": None,
                    "review_stage": ReviewStage.NOT_STARTED.value,
                    "clarification_prompt": prompt,
                }

            return {
                "lsa_review": {
                    "completed": True,
                    "reviewer_id": reviewer_id,
                    "action": action,
                    "notes": notes,
                    "reviewed_at": now_iso,
                },
                "escalation_required": bool(state.get("escalation_required")) or action == "escalate",
                "review_stage": ReviewStage.PENDING_RM_DECISION.value,
            }

        def route_after_lsa_review(state: WorkflowState) -> str:
            if state.get("review_stage") == ReviewStage.NOT_STARTED.value and state.get("clarification_prompt"):
                return "clarification_gate"
            return "rm_decision_gate"

        def rm_decision_gate_node(state: WorkflowState) -> Dict[str, Any]:
            req_id = state["request_id"]
            payload = interrupt({
                "type": "rm_decision",
                "request_id": req_id,
                "review_stage": ReviewStage.PENDING_RM_DECISION.value,
                "lsa_review": state.get("lsa_review"),
                "recommendation": state.get("recommendation", ""),
            })

            if not isinstance(payload, dict):
                raise InvalidApprovalActionError("RM decision payload must be a dict")
            role = payload.get("role")
            if role != "relationship_manager":
                raise AuthorizationActionError(f"Role '{role}' is not authorized for Relationship Manager decision")

            decision = payload.get("decision")
            if decision not in ALLOWED_RM_DECISIONS:
                raise InvalidApprovalActionError(f"Invalid RM decision '{decision}'")

            manager_id = str(payload.get("actor_id") or "").strip()
            lsa_review = state.get("lsa_review")
            if decision in ("approve", "reject"):
                validate_rm_separation_of_duty(lsa_review, manager_id)
            feedback = str(payload.get("feedback") or "").strip()

            if decision == "reject" and not feedback:
                raise InvalidApprovalActionError("Rejection feedback is required")
            if decision == "escalate":
                if not feedback:
                    raise InvalidApprovalActionError("Escalation reason is required")
                # Escalation is NOT a final decision — keep decision=None so UIs never show it as final.
                return {"escalation_required": True, "feedback": feedback, "decision": None}
            if decision == "clarify":
                prompt = str(payload.get("clarification_prompt") or feedback).strip()
                if not prompt:
                    raise InvalidApprovalActionError("clarification_prompt is required")
                return {
                    "lsa_review": None,
                    "review_stage": ReviewStage.NOT_STARTED.value,
                    "clarification_prompt": prompt,
                }

            target_status = StateStatus.APPROVED if decision == "approve" else StateStatus.REJECTED
            updated = update_status(dict(state), target_status, actor=manager_id)
            return {
                "decision": target_status.value,
                "feedback": feedback,
                "decided_by": manager_id,
                "decided_at": _utc_now_iso(),
                "review_stage": ReviewStage.DECIDED.value,
                "status": target_status,
                "status_history": updated["status_history"],
            }

        def route_after_rm_decision(state: WorkflowState) -> str:
            if state.get("review_stage") == ReviewStage.NOT_STARTED.value and state.get("clarification_prompt"):
                return "clarification_gate"
            if state.get("decision") in (StateStatus.APPROVED.value, StateStatus.REJECTED.value):
                return "END"
            # Stay paused at RM gate on escalate
            return "rm_decision_gate"

        graph.add_node("supervisor_intake", supervisor_intake_node)
        graph.add_node("account_investigation", account_investigation_node)
        graph.add_node("policy_research", policy_research_node)
        graph.add_node("eligibility_assessment", eligibility_assessment_node)
        graph.add_node("build_recommendation", build_recommendation_node)
        graph.add_node("clarification_gate", clarification_gate_node)
        graph.add_node("lsa_review_gate", lsa_review_gate_node)
        graph.add_node("rm_decision_gate", rm_decision_gate_node)

        graph.add_edge(START, "supervisor_intake")
        graph.add_conditional_edges(
            "supervisor_intake",
            route_after_supervisor,
            {
                "clarification_gate": "clarification_gate",
                "account_investigation": "account_investigation",
            },
        )
        graph.add_conditional_edges(
            "account_investigation",
            route_after_account_investigation,
            {
                "build_recommendation": "build_recommendation",
                "policy_research": "policy_research",
            },
        )
        graph.add_conditional_edges(
            "policy_research",
            route_after_policy,
            {
                "build_recommendation": "build_recommendation",
                "eligibility_assessment": "eligibility_assessment",
            },
        )
        graph.add_edge("eligibility_assessment", "build_recommendation")
        graph.add_edge("build_recommendation", "lsa_review_gate")
        graph.add_conditional_edges(
            "clarification_gate",
            route_after_clarification,
            {
                "supervisor_intake": "supervisor_intake",
                "account_investigation": "account_investigation",
            },
        )
        graph.add_conditional_edges(
            "lsa_review_gate",
            route_after_lsa_review,
            {
                "clarification_gate": "clarification_gate",
                "rm_decision_gate": "rm_decision_gate",
            },
        )
        graph.add_conditional_edges(
            "rm_decision_gate",
            route_after_rm_decision,
            {
                "clarification_gate": "clarification_gate",
                "rm_decision_gate": "rm_decision_gate",
                "END": END,
            },
        )

        return graph.compile(checkpointer=checkpointer)

    def _sync_after_graph(
        self,
        request_id: str,
        expected_version: int,
        graph_result: Dict[str, Any],
        extra_audit_events: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        clean_state = {k: v for k, v in graph_result.items() if k != "__interrupt__"}
        return self.store.update_request_cas(
            request_id=request_id,
            expected_version=expected_version,
            new_state=clean_state,
            audit_events=extra_audit_events,
        )

    def start_request(
        self,
        customer_id: str,
        request_type: str,
        context: Optional[Dict[str, Any]] = None,
        loan_id: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        actor_id: Optional[str] = None,
        actor_role: str = "customer",
    ) -> Tuple[Dict[str, Any], bool]:
        """Create a persistent request and run the LangGraph workflow up to its first pause."""
        record, created_new = self.store.create_request(
            customer_id=customer_id,
            request_type=request_type,
            context=context,
            loan_id=loan_id,
            idempotency_key=idempotency_key,
            actor_id=actor_id,
            actor_role=actor_role,
        )
        if not created_new:
            return record, False

        req_id = record["request_id"]
        initial_state = dict(record["state"])
        initial_state["investigation_cycle"] = 1

        config = {"configurable": {"thread_id": req_id}}
        with get_sqlite_saver(self.db_path) as saver:
            compiled = self._build_graph(saver)
            result = compiled.invoke(initial_state, config=config)

        # If paused at clarification_gate, ensure awaiting_info status & clarification record
        interrupts = result.get("__interrupt__") or []
        if interrupts and isinstance(interrupts[0].value, dict) and interrupts[0].value.get("type") == "customer_clarification":
            intr = interrupts[0].value
            update_status(result, StateStatus.AWAITING_INFO, actor="workflow")
            updated = self._sync_after_graph(
                req_id,
                record["version"],
                result,
                extra_audit_events=[
                    {
                        "event_type": "clarification_requested",
                        "actor_id": "supervisor",
                        "actor_role": "agent",
                        "from_status": StateStatus.SUBMITTED.value,
                        "to_status": StateStatus.AWAITING_INFO.value,
                        "summary": f"Customer clarification requested: {intr.get('prompt')}",
                        "payload": intr,
                        "idempotency_key": f"clar_req:{req_id}:c1",
                    }
                ],
            )
            self.store.create_clarification(
                request_id=req_id,
                requested_by="supervisor",
                requested_role="agent",
                prompt=str(intr.get("prompt")),
                missing_fields=list(intr.get("missing_information") or []),
            )
            self.store.record_notification(
                request_id=req_id,
                customer_id=updated["customer_id"] or customer_id,
                status_at_notification=StateStatus.AWAITING_INFO.value,
                message=f"Clarification required: {intr.get('prompt')}",
            )
            return updated, True

        updated = self._sync_after_graph(req_id, record["version"], result)
        self.store.record_notification(
            request_id=req_id,
            customer_id=updated["customer_id"],
            status_at_notification=updated["status"],
            message=f"Request '{request_type}' investigation completed and is awaiting employee review.",
        )
        return updated, True

    def submit_clarification(
        self,
        request_id: str,
        customer_id: str,
        response_payload: Dict[str, Any],
        expected_version: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Submit customer clarification and resume the paused LangGraph workflow."""
        record = self.store.get_request(request_id)
        if record["status"] != StateStatus.AWAITING_INFO.value:
            raise ClarificationError(
                f"Clarification cannot be submitted when status is '{record['status']}'"
            )
        try:
            validated = ClarificationResponsePayload.model_validate(response_payload)
        except Exception as exc:
            raise ClarificationError(f"Invalid clarification response: {exc}") from exc
        clean_response = validated.model_dump(exclude_none=True)

        ver = record["version"] if expected_version is None else expected_version
        if record["version"] != ver:
            from backend.app.workflows.persistence import ConcurrencyConflictError
            raise ConcurrencyConflictError(f"Expected version {ver}, got {record['version']}")

        config = {"configurable": {"thread_id": request_id}}
        with get_sqlite_saver(self.db_path) as saver:
            compiled = self._build_graph(saver)
            result = compiled.invoke(Command(resume=clean_response), config=config)

        updated = self._sync_after_graph(request_id, ver, result)
        self.store.answer_clarification(request_id, clean_response)
        self._record_stage_audit(
            request_id,
            event_type="clarification_submitted",
            actor_id=customer_id,
            actor_role="customer",
            from_status=StateStatus.AWAITING_INFO.value,
            to_status=StateStatus.UNDER_INVESTIGATION.value,
            summary="Customer submitted clarification; resumed workflow investigation.",
            payload={"response": clean_response},
        )
        self.store.record_notification(
            request_id=request_id,
            customer_id=updated["customer_id"],
            status_at_notification=updated["status"],
            message="Clarification received; updated investigation is awaiting employee review.",
        )
        return updated

    def submit_lsa_review(
        self,
        request_id: str,
        reviewer_id: str,
        reviewer_role: str = "loan_servicing_agent",
        action: str = "complete_review",
        notes: str = "",
        clarification_prompt: Optional[str] = None,
        missing_fields: Optional[List[str]] = None,
        expected_version: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Execute mandatory LSA review and advance the paused LangGraph checkpoint."""
        if reviewer_role != "loan_servicing_agent":
            raise AuthorizationActionError(
                f"Role '{reviewer_role}' cannot perform Loan Servicing Agent review"
            )
        if not isinstance(reviewer_id, str) or not reviewer_id.strip():
            raise InvalidApprovalActionError("reviewer_id is required")
        if action not in ALLOWED_LSA_ACTIONS:
            raise InvalidApprovalActionError(f"Invalid LSA action '{action}'")
        record = self.store.get_request(request_id)
        if record["status"] != StateStatus.AWAITING_APPROVAL.value:
            raise InvalidApprovalActionError(
                f"LSA review requires status '{StateStatus.AWAITING_APPROVAL.value}', got '{record['status']}'"
            )
        ver = record["version"] if expected_version is None else expected_version
        if record["version"] != ver:
            from backend.app.workflows.persistence import ConcurrencyConflictError
            raise ConcurrencyConflictError(f"Expected version {ver}, got {record['version']}")
        if action == "escalate" and not notes.strip():
            raise InvalidApprovalActionError("Escalation notes are required")
        if action == "clarify" and not (clarification_prompt or notes).strip():
            raise InvalidApprovalActionError("clarification_prompt is required")

        config = {"configurable": {"thread_id": request_id}}
        payload = {
            "role": reviewer_role,
            "actor_id": reviewer_id.strip(),
            "action": action,
            "notes": notes.strip(),
            "clarification_prompt": (clarification_prompt or notes).strip(),
        }
        with get_sqlite_saver(self.db_path) as saver:
            compiled = self._build_graph(saver)
            result = compiled.invoke(Command(resume=payload), config=config)

        if action == "clarify":
            prompt = payload["clarification_prompt"]
            update_status(result, StateStatus.AWAITING_INFO, actor=reviewer_id.strip())
            updated = self._sync_after_graph(
                request_id,
                ver,
                result,
                extra_audit_events=[
                    {
                        "event_type": "clarification_requested",
                        "actor_id": reviewer_id.strip(),
                        "actor_role": reviewer_role,
                        "from_status": StateStatus.AWAITING_APPROVAL.value,
                        "to_status": StateStatus.AWAITING_INFO.value,
                        "summary": f"LSA requested customer clarification: {prompt}",
                        "payload": {"prompt": prompt, "missing_fields": missing_fields or []},
                    }
                ],
            )
            self.store.create_clarification(
                request_id=request_id,
                requested_by=reviewer_id.strip(),
                requested_role=reviewer_role,
                prompt=prompt,
                missing_fields=missing_fields,
            )
            self.store.record_notification(
                request_id=request_id,
                customer_id=record["customer_id"],
                status_at_notification=StateStatus.AWAITING_INFO.value,
                message=f"Clarification requested: {prompt}",
            )
            return updated

        event_type = "escalation" if action == "escalate" else "employee_review"
        summary = (
            f"LSA escalated case to Relationship Manager: {notes.strip()}"
            if action == "escalate"
            else "Loan Servicing Agent completed review; forwarded to Relationship Manager."
        )
        return self._sync_after_graph(
            request_id,
            ver,
            result,
            extra_audit_events=[
                {
                    "event_type": event_type,
                    "actor_id": reviewer_id.strip(),
                    "actor_role": reviewer_role,
                    "from_status": StateStatus.AWAITING_APPROVAL.value,
                    "to_status": StateStatus.AWAITING_APPROVAL.value,
                    "summary": summary,
                    "payload": {"action": action, "notes": notes.strip()},
                }
            ],
        )

    def submit_rm_decision(
        self,
        request_id: str,
        manager_id: str,
        manager_role: str = "relationship_manager",
        decision: str = "approve",
        feedback: str = "",
        clarification_prompt: Optional[str] = None,
        missing_fields: Optional[List[str]] = None,
        expected_version: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Execute RM decision after mandatory LSA review and advance LangGraph to completion."""
        if manager_role != "relationship_manager":
            raise AuthorizationActionError(
                f"Role '{manager_role}' is not authorized to perform Relationship Manager decisions"
            )
        if not isinstance(manager_id, str) or not manager_id.strip():
            raise InvalidApprovalActionError("manager_id is required")
        if decision not in ALLOWED_RM_DECISIONS:
            raise InvalidApprovalActionError(f"Invalid RM decision '{decision}'")

        record = self.store.get_request(request_id)
        if record["status"] != StateStatus.AWAITING_APPROVAL.value:
            raise InvalidApprovalActionError(
                f"RM decision requires status '{StateStatus.AWAITING_APPROVAL.value}', got '{record['status']}'"
            )
        ver = record["version"] if expected_version is None else expected_version
        if record["version"] != ver:
            from backend.app.workflows.persistence import ConcurrencyConflictError
            raise ConcurrencyConflictError(f"Expected version {ver}, got {record['version']}")

        if decision in ("approve", "reject"):
            if not record["lsa_review_completed"] or record["review_stage"] != ReviewStage.PENDING_RM_DECISION.value:
                raise ReviewPrerequisiteError(
                    "Mandatory Loan Servicing Agent review must be completed before Relationship Manager approval or rejection."
                )
            validate_rm_separation_of_duty(record["state"].get("lsa_review"), manager_id)

        clean_feedback = feedback.strip() if isinstance(feedback, str) else ""
        if decision == "reject" and not clean_feedback:
            raise InvalidApprovalActionError("Rejection feedback is required")
        if decision == "escalate" and not clean_feedback:
            raise InvalidApprovalActionError("Escalation reason is required")
        if decision == "clarify" and not (clarification_prompt or clean_feedback).strip():
            raise InvalidApprovalActionError("clarification_prompt is required")

        config = {"configurable": {"thread_id": request_id}}
        payload = {
            "role": manager_role,
            "actor_id": manager_id.strip(),
            "decision": decision,
            "feedback": clean_feedback,
            "clarification_prompt": (clarification_prompt or clean_feedback).strip(),
        }
        with get_sqlite_saver(self.db_path) as saver:
            compiled = self._build_graph(saver)
            result = compiled.invoke(Command(resume=payload), config=config)

        if decision == "clarify":
            prompt = payload["clarification_prompt"]
            update_status(result, StateStatus.AWAITING_INFO, actor=manager_id.strip())
            updated = self._sync_after_graph(
                request_id,
                ver,
                result,
                extra_audit_events=[
                    {
                        "event_type": "clarification_requested",
                        "actor_id": manager_id.strip(),
                        "actor_role": manager_role,
                        "from_status": StateStatus.AWAITING_APPROVAL.value,
                        "to_status": StateStatus.AWAITING_INFO.value,
                        "summary": f"RM requested customer clarification: {prompt}",
                        "payload": {"prompt": prompt, "missing_fields": missing_fields or []},
                    }
                ],
            )
            self.store.create_clarification(
                request_id=request_id,
                requested_by=manager_id.strip(),
                requested_role=manager_role,
                prompt=prompt,
                missing_fields=missing_fields,
            )
            self.store.record_notification(
                request_id=request_id,
                customer_id=record["customer_id"],
                status_at_notification=StateStatus.AWAITING_INFO.value,
                message=f"Clarification requested: {prompt}",
            )
            return updated

        if decision == "escalate":
            return self._sync_after_graph(
                request_id,
                ver,
                result,
                extra_audit_events=[
                    {
                        "event_type": "escalation",
                        "actor_id": manager_id.strip(),
                        "actor_role": manager_role,
                        "from_status": StateStatus.AWAITING_APPROVAL.value,
                        "to_status": StateStatus.AWAITING_APPROVAL.value,
                        "summary": f"RM escalated case: {clean_feedback}",
                        "payload": {"decision": "escalate", "feedback": clean_feedback},
                    }
                ],
            )

        target_val = StateStatus.APPROVED.value if decision == "approve" else StateStatus.REJECTED.value
        summary = (
            "Relationship Manager approved request."
            if decision == "approve"
            else f"Relationship Manager rejected request: {clean_feedback}"
        )
        updated = self._sync_after_graph(
            request_id,
            ver,
            result,
            extra_audit_events=[
                {
                    "event_type": "employee_decision",
                    "actor_id": manager_id.strip(),
                    "actor_role": manager_role,
                    "from_status": StateStatus.AWAITING_APPROVAL.value,
                    "to_status": target_val,
                    "summary": summary,
                    "payload": {
                        "decision": target_val,
                        "feedback": clean_feedback,
                        "recommendation_at_review": result.get("recommendation", ""),
                        "eligibility_status": result.get("eligibility_status"),
                    },
                }
            ],
        )
        notif_msg = (
            "Your loan servicing request has been approved."
            if decision == "approve"
            else f"Your loan servicing request was rejected. Reason: {clean_feedback}"
        )
        self.store.record_notification(
            request_id=request_id,
            customer_id=updated["customer_id"],
            status_at_notification=target_val,
            message=notif_msg,
        )
        return updated

    def get_checkpoint_snapshot(self, request_id: str) -> Dict[str, Any]:
        """Inspect persisted LangGraph checkpoint state for recovery verification."""
        config = {"configurable": {"thread_id": request_id}}
        with get_sqlite_saver(self.db_path) as saver:
            compiled = self._build_graph(saver)
            snapshot = compiled.get_state(config)
            return {
                "values": dict(snapshot.values) if snapshot and snapshot.values else {},
                "next": tuple(snapshot.next) if snapshot else (),
            }
