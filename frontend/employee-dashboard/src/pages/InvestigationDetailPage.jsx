import React, { useCallback, useEffect, useRef, useState } from "react";
import { StatusBadge } from "../components/StatusBadge";
import { employeeApi } from "../services/apiClient";
import {
  formatDateOnly,
  formatDateTime,
  formatINR,
  formatRequestType,
  formatStatusText,
  getCurrentStatusSummary,
  isFinalizedStatus,
} from "../utils/formatters";

export function InvestigationDetailPage({ session, requestId, onBack, onActionCompleted, onUnauthorized }) {
  const [detail, setDetail] = useState(null);
  const [audit, setAudit] = useState([]);
  const [uploadedDocs, setUploadedDocs] = useState([]);
  const [docNotes, setDocNotes] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [actionMsg, setActionMsg] = useState("");
  const [submitting, setSubmitting] = useState(false);

  // LSA Form
  const [lsaAction, setLsaAction] = useState("complete_review");
  const [lsaNotes, setLsaNotes] = useState("");
  const [lsaClarPrompt, setLsaClarPrompt] = useState("");

  // RM Form
  const [rmDecision, setRmDecision] = useState("approve");
  const [rmFeedback, setRmFeedback] = useState("");
  const [rmClarPrompt, setRmClarPrompt] = useState("");

  const activeAbortRef = useRef(null);
  const detailSeqRef = useRef(0);

  const loadData = useCallback(async () => {
    if (!session?.token || !requestId) return;
    if (activeAbortRef.current) {
      activeAbortRef.current.abort();
      activeAbortRef.current = null;
    }
    const seq = ++detailSeqRef.current;
    const controller = new AbortController();
    activeAbortRef.current = controller;

    setLoading(true);
    setError("");
    try {
      const [reqData, auditData, docsData] = await Promise.all([
        employeeApi.getRequestDetail(session.token, requestId, controller.signal),
        employeeApi.getAuditHistory(session.token, requestId, controller.signal),
        employeeApi.listDocuments(session.token, { request_id: requestId }, controller.signal).catch(() => []),
      ]);
      if (seq !== detailSeqRef.current) return;
      setDetail(reqData);
      setAudit(Array.isArray(auditData) ? auditData : []);
      setUploadedDocs(Array.isArray(docsData) ? docsData : []);
    } catch (err) {
      if (err.name === "AbortError" || seq !== detailSeqRef.current) return;
      if (err.status === 401 && typeof onUnauthorized === "function") {
        onUnauthorized(err.message);
        return;
      }
      setError(err.message || "Unable to load investigation details.");
    } finally {
      if (activeAbortRef.current === controller) {
        activeAbortRef.current = null;
      }
      if (seq === detailSeqRef.current) {
        setLoading(false);
      }
    }
  }, [session?.token, requestId, onUnauthorized]);

  useEffect(() => {
    setDetail(null);
    setAudit([]);
    setError("");
    setActionMsg("");
    loadData();
    return () => {
      if (activeAbortRef.current) {
        activeAbortRef.current.abort();
        activeAbortRef.current = null;
      }
    };
  }, [loadData]);

  const handleLsaSubmit = async (e) => {
    e.preventDefault();
    setError("");
    setActionMsg("");
    if (lsaAction === "clarify" && !lsaClarPrompt.trim()) {
      setError("Please provide a clarification prompt when returning the request to the customer.");
      return;
    }
    setSubmitting(true);
    try {
      const updated = await employeeApi.submitLsaReview(session.token, requestId, {
        action: lsaAction,
        notes: lsaNotes.trim() || `LSA action: ${lsaAction}`,
        clarification_prompt: lsaAction === "clarify" ? lsaClarPrompt.trim() : null,
        expected_version: detail?.version,
      });
      setDetail(updated);
      setLsaNotes("");
      setLsaClarPrompt("");
      setActionMsg(`Loan Servicing Agent action '${lsaAction}' recorded.`);
      const auditData = await employeeApi.getAuditHistory(session.token, requestId);
      setAudit(Array.isArray(auditData) ? auditData : []);
      if (typeof onActionCompleted === "function") await onActionCompleted();
    } catch (err) {
      setError(err.message || "LSA review submission failed.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleRmSubmit = async (e) => {
    e.preventDefault();
    setError("");
    setActionMsg("");
    if (rmDecision === "reject" && !rmFeedback.trim()) {
      setError("Feedback is mandatory when rejecting a loan servicing request.");
      return;
    }
    if (rmDecision === "escalate" && !rmFeedback.trim()) {
      setError("Escalation justification is required in feedback.");
      return;
    }
    if (rmDecision === "clarify" && !rmClarPrompt.trim()) {
      setError("Clarification prompt is required when requesting customer clarification.");
      return;
    }
    setSubmitting(true);
    try {
      const updated = await employeeApi.submitRmDecision(session.token, requestId, {
        decision: rmDecision,
        feedback: rmFeedback.trim() || `RM decision: ${rmDecision}`,
        clarification_prompt: rmDecision === "clarify" ? rmClarPrompt.trim() : null,
        expected_version: detail?.version,
      });
      setDetail(updated);
      setRmFeedback("");
      setRmClarPrompt("");
      setActionMsg(`Relationship Manager decision '${rmDecision}' recorded cleanly.`);
      const auditData = await employeeApi.getAuditHistory(session.token, requestId);
      setAudit(Array.isArray(auditData) ? auditData : []);
      if (typeof onActionCompleted === "function") await onActionCompleted();
    } catch (err) {
      if (err.status === 401 && typeof onUnauthorized === "function") {
        onUnauthorized(err.message);
        return;
      }
      setError(err.message || "RM decision submission failed.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleVerifyDocument = async (documentId, targetStatus) => {
    setError("");
    setActionMsg("");
    const notes = (docNotes[documentId] || "").trim();
    if (targetStatus === "rejected" && !notes) {
      setError("Verification notes are required when rejecting an uploaded document.");
      return;
    }
    try {
      const updated = await employeeApi.verifyDocument(session.token, documentId, {
        status: targetStatus,
        notes,
      });
      setUploadedDocs((prev) => prev.map((d) => (d.document_id === documentId ? updated : d)));
      setActionMsg(`Document ${documentId} marked '${targetStatus}'.`);
      const auditData = await employeeApi.getAuditHistory(session.token, requestId);
      setAudit(Array.isArray(auditData) ? auditData : []);
    } catch (err) {
      if (err.status === 401 && typeof onUnauthorized === "function") {
        onUnauthorized(err.message);
        return;
      }
      setError(err.message || "Document verification failed.");
    }
  };

  const handleDownloadDocument = async (doc) => {
    setError("");
    try {
      const blob = await employeeApi.downloadDocumentBlob(session.token, doc.document_id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = doc.original_filename || doc.document_id;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err.message || "Could not download document.");
    }
  };

  if (loading && !detail) {
    return <div className="card">Loading investigation workbench for {requestId}...</div>;
  }

  if (error && !detail) {
    return (
      <div className="stack-md">
        <div className="alert alert-danger">{error}</div>
        <button type="button" className="btn btn-secondary" onClick={onBack}>
          ← Back to Queue
        </button>
      </div>
    );
  }

  if (!detail) return null;

  const customer = detail.customer_profile;
  const loan = detail.loan_details;
  const payments = detail.payment_history || [];
  const calc = detail.calculation_results || {};
  const policyFindings = detail.policy_findings || [];
  const eligCond = detail.eligibility_conditions || {};
  const metConds = eligCond.met || [];
  const unmetConds = eligCond.unmet || [];
  const unknownConds = eligCond.unknown || [];
  const infoNotes = detail.informational_findings || [];
  const checklist = detail.document_checklist?.required_docs || [];
  const explain = detail.explainability || {};

  const isTerminal = isFinalizedStatus(detail.status);
  const statusSummary = getCurrentStatusSummary(detail);
  const canLsaAct =
    session?.role === "loan_servicing_agent" &&
    detail.status === "awaiting_approval" &&
    !detail.lsa_review_completed;
  const isRm = session?.role === "relationship_manager";

  return (
    <div className="stack-lg">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <button type="button" className="btn btn-secondary" onClick={onBack}>
          ← Back to Queue
        </button>
        <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
          <StatusBadge status={detail.status} />
          <StatusBadge status={detail.review_stage || "not_started"} />
          {detail.eligibility_status && <StatusBadge status={detail.eligibility_status} />}
          <span style={{ fontSize: 12, color: "var(--slate-500)" }}>v{detail.version}</span>
        </div>
      </div>

      {detail.escalation_required && (
        <div className="alert alert-warning">
          <strong>Manual Escalation Flagged:</strong> Policy evidence was incomplete or an employee escalated this case for careful manual review.
        </div>
      )}
      {error && (
        <div className="alert alert-danger" role="alert">
          {error}
        </div>
      )}
      {actionMsg && <div className="alert alert-success">{actionMsg}</div>}

      {/* Header & Recommendation */}
      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">
              {formatRequestType(detail.request_type)} — <code>{detail.request_id}</code>
            </h2>
            <p className="card-subtitle">
              Customer: {detail.customer_id} · Loan: {detail.loan_id || "Unspecified"} · Updated{" "}
              {formatDateTime(detail.updated_at || detail.created_at)}
            </p>
          </div>
          <div>
            <StatusBadge
              status={isTerminal ? detail.status : detail.lsa_review_completed ? "verified" : "pending"}
              label={
                isTerminal
                  ? statusSummary.label
                  : detail.lsa_review_completed
                    ? "LSA Review Complete"
                    : "LSA Review Pending"
              }
            />
          </div>
        </div>
        <div className={`alert alert-${statusSummary.variant}`} style={{ marginBottom: 10 }}>
          <strong>Current Status:</strong> {statusSummary.message}
        </div>
        {isTerminal ? (
          <details
            style={{
              marginBottom: 10,
              padding: "8px 12px",
              background: "var(--surface-bg)",
              borderRadius: 8,
              border: "1px solid var(--slate-200)",
            }}
          >
            <summary style={{ cursor: "pointer", fontWeight: 650, fontSize: 13, color: "var(--navy-800)" }}>
              Historical AI Investigation Recommendation (Pre-Decision Snapshot)
            </summary>
            <p style={{ margin: "8px 0 0", fontSize: 13, color: "var(--slate-700)" }}>
              {detail.recommendation || "Unavailable"}
            </p>
          </details>
        ) : (
          <div className="alert alert-info" style={{ marginBottom: 10 }}>
            <strong>AI Recommendation:</strong> {detail.recommendation || "Unavailable"}
          </div>
        )}
        <p style={{ margin: 0, color: "var(--navy-800)" }}>{detail.explanation}</p>
      </section>

      {/* Human-in-the-Loop Panels */}
      <section className="card" style={{ borderColor: "var(--teal-600)" }}>
        <div className="card-header">
          <div>
            <h3 className="card-title">Human Review & Authorization</h3>
            <p className="card-subtitle">
              Mandatory workflow: Loan Servicing Agent review first → Relationship Manager final decision second.
            </p>
          </div>
        </div>

        {isTerminal ? (
          <div className={`alert alert-${statusSummary.variant}`}>
            <strong>Read-Only Final Decision Recorded ({formatStatusText(detail.status)}):</strong>{" "}
            {detail.feedback || "No feedback recorded."}
            <div style={{ marginTop: 4, fontSize: 12.5 }}>
              {detail.decided_by ? `Decided by ${detail.decided_by}` : "Final employee decision recorded"}
              {detail.decided_at ? ` on ${formatDateTime(detail.decided_at)}` : ""}. Investigation details and audit history remain preserved in read-only mode.
            </div>
          </div>
        ) : detail.status === "awaiting_info" ? (
          <div className="alert alert-warning">
            <strong>Awaiting Customer Clarification:</strong> {detail.clarification_prompt || "Waiting for customer reply."}
          </div>
        ) : (
          <div className="grid-2">
            {/* LSA Panel */}
            <div className="card" style={{ background: "var(--surface-bg)" }}>
              <h4 className="card-title" style={{ marginBottom: 6 }}>
                Stage 1: Loan Servicing Agent Review
              </h4>
              {detail.lsa_review_completed ? (
                <div className="alert alert-success">
                  Mandatory LSA review is complete. Forwarded to Relationship Manager for final decision.
                  {detail.lsa_review && (
                    <div style={{ marginTop: 6, fontSize: 12.5 }}>
                      Reviewed by <strong>{detail.lsa_review.reviewer_id}</strong> ({detail.lsa_review.action})
                      {detail.lsa_review.reviewed_at ? ` at ${formatDateTime(detail.lsa_review.reviewed_at)}` : ""}
                      {detail.lsa_review.notes ? ` · Notes: ${detail.lsa_review.notes}` : ""}
                    </div>
                  )}
                </div>
              ) : session?.role !== "loan_servicing_agent" ? (
                <div className="alert alert-info">
                  Awaiting Loan Servicing Agent review. Only users with role <code>loan_servicing_agent</code> can complete Stage 1 (LSA cannot approve/reject).
                </div>
              ) : (
                <form onSubmit={handleLsaSubmit} className="stack-md">
                  <div className="field">
                    <label htmlFor="lsa-action">LSA Review Action</label>
                    <select
                      id="lsa-action"
                      className="select"
                      value={lsaAction}
                      onChange={(e) => setLsaAction(e.target.value)}
                    >
                      <option value="complete_review">Complete Review (Forward to RM)</option>
                      <option value="clarify">Request Customer Clarification</option>
                      <option value="escalate">Escalate & Forward to RM</option>
                    </select>
                  </div>
                  {lsaAction === "clarify" && (
                    <div className="field">
                      <label htmlFor="lsa-clar-prompt">Clarification Prompt for Customer</label>
                      <input
                        id="lsa-clar-prompt"
                        className="input"
                        placeholder="Specify missing loan ID, dates, or explanation..."
                        value={lsaClarPrompt}
                        onChange={(e) => setLsaClarPrompt(e.target.value)}
                        required
                      />
                    </div>
                  )}
                  <div className="field">
                    <label htmlFor="lsa-notes">Review Notes</label>
                    <textarea
                      id="lsa-notes"
                      rows={2}
                      className="textarea"
                      placeholder="Document evidence checks performed..."
                      value={lsaNotes}
                      onChange={(e) => setLsaNotes(e.target.value)}
                    />
                  </div>
                  <button type="submit" className="btn btn-primary" disabled={!canLsaAct || submitting}>
                    {submitting ? "Submitting..." : "Submit LSA Review"}
                  </button>
                </form>
              )}
            </div>

            {/* RM Panel */}
            <div className="card" style={{ background: "var(--surface-bg)" }}>
              <h4 className="card-title" style={{ marginBottom: 6 }}>
                Stage 2: Relationship Manager Decision
              </h4>
              {!isRm ? (
                <div className="alert alert-info">
                  Final approval/rejection belongs exclusively to <code>relationship_manager</code>. Your role (<code>{session?.role}</code>) cannot authorize decisions.
                </div>
              ) : !detail.lsa_review_completed ? (
                <div className="alert alert-warning">
                  <strong>Locked:</strong> Mandatory Loan Servicing Agent review must complete before the Relationship Manager can approve or reject this request.
                </div>
              ) : (
                <form onSubmit={handleRmSubmit} className="stack-md">
                  {detail.lsa_review?.reviewer_id &&
                    session?.actorId &&
                    detail.lsa_review.reviewer_id.toLowerCase() === session.actorId.toLowerCase() && (
                      <div className="alert alert-danger">
                        <strong>Separation of Duty Warning:</strong> You completed Stage 1 LSA review on this case. Server policy blocks the same employee from issuing the final RM approval/rejection.
                      </div>
                    )}
                  <div className="field">
                    <label htmlFor="rm-decision">RM Decision</label>
                    <select
                      id="rm-decision"
                      className="select"
                      value={rmDecision}
                      onChange={(e) => setRmDecision(e.target.value)}
                    >
                      <option value="approve">Approve Request (Terminal)</option>
                      <option value="reject">Reject Request (Terminal)</option>
                      <option value="escalate">Flag Escalation</option>
                      <option value="clarify">Return for Customer Clarification</option>
                    </select>
                  </div>
                  {rmDecision === "clarify" && (
                    <div className="field">
                      <label htmlFor="rm-clar">Clarification Prompt</label>
                      <input
                        id="rm-clar"
                        className="input"
                        value={rmClarPrompt}
                        onChange={(e) => setRmClarPrompt(e.target.value)}
                        required
                      />
                    </div>
                  )}
                  <div className="field">
                    <label htmlFor="rm-feedback">
                      Decision Rationale / Feedback {rmDecision === "reject" ? "(Required)" : ""}
                    </label>
                    <textarea
                      id="rm-feedback"
                      rows={2}
                      className="textarea"
                      placeholder="Record final decision rationale..."
                      value={rmFeedback}
                      onChange={(e) => setRmFeedback(e.target.value)}
                      required={rmDecision === "reject"}
                    />
                  </div>
                  <button
                    type="submit"
                    className={`btn ${rmDecision === "reject" ? "btn-danger" : "btn-primary"}`}
                    disabled={submitting}
                  >
                    {submitting ? "Recording..." : "Submit Final RM Decision"}
                  </button>
                </form>
              )}
            </div>
          </div>
        )}
      </section>

      {/* Customer & Loan Profile + Deterministic Calculations */}
      <div className="grid-2">
        <section className="card">
          <h3 className="card-title" style={{ marginBottom: 12 }}>Customer & Loan Details</h3>
          {!customer && !loan ? (
            <div className="alert alert-warning">Customer / loan records were not found in CSV storage.</div>
          ) : (
            <div className="stack-md" style={{ fontSize: 13 }}>
              {customer && (
                <div>
                  <strong>{customer.full_name}</strong> ({customer.customer_id}) · {formatStatusText(customer.employment_type)} · Income{" "}
                  {formatINR(customer.annual_income)} · {customer.city}
                </div>
              )}
              {loan ? (
                <div className="table-wrap">
                  <table>
                    <tbody>
                      <tr>
                        <th>Loan / Type</th>
                        <td>
                          {loan.loan_id} ({formatStatusText(loan.loan_type)})
                        </td>
                      </tr>
                      <tr>
                        <th>Principal / Rate / Term</th>
                        <td className="tabular-nums">
                          {formatINR(loan.principal)} · {loan.annual_rate}% · {loan.term_months} mo
                        </td>
                      </tr>
                      <tr>
                        <th>Calculated vs Stated EMI</th>
                        <td className="tabular-nums">
                          {formatINR(calc.calculated_emi)} vs {formatINR(loan.stated_emi)}{" "}
                          {calc.emi_valid !== null && (
                            <StatusBadge
                              status={calc.emi_valid ? "verified" : "danger"}
                              label={calc.emi_valid ? "Valid" : "Mismatch"}
                            />
                          )}
                        </td>
                      </tr>
                      <tr>
                        <th>Age / On-Time EMIs / DTI</th>
                        <td className="tabular-nums">
                          {loan.age_months ?? "Unknown"} mo · {loan.on_time_emi_count ?? "Unknown"} on-time ·{" "}
                          {loan.dti_ratio !== null && loan.dti_ratio !== undefined ? `${loan.dti_ratio}%` : "Unknown"}
                        </td>
                      </tr>
                      <tr>
                        <th>Deferrals / Date Changes</th>
                        <td className="tabular-nums">
                          Consecutive: {loan.consecutive_deferred ?? "Unknown"} · Total deferrals: {loan.total_deferrals ?? "Unknown"} · Due:{" "}
                          {loan.original_due_date || "—"}
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="alert alert-warning">Loan details unavailable or missing.</div>
              )}
            </div>
          )}
        </section>

        <section className="card">
          <h3 className="card-title" style={{ marginBottom: 12 }}>Explainable AI Breakdown</h3>
          <div className="stack-md" style={{ fontSize: 12.5 }}>
            <div>
              <strong>Verified Facts:</strong> Integration = <code>{explain.verified_facts?.integration_status || calc.integration_status || "unknown"}</code> · Met:{" "}
              {(explain.verified_facts?.met_conditions || []).join(", ") || "none"} · Unmet:{" "}
              {(explain.verified_facts?.unmet_conditions || []).join(", ") || "none"}
            </div>
            <div>
              <strong>Unknown / Missing Info:</strong>{" "}
              {(explain.unknown_information?.missing_information || detail.missing_information || []).join("; ") || "None"}
            </div>
            <div>
              <strong>AI Narrative Summary ({explain.ai_summary_status || "disabled"}):</strong>{" "}
              {explain.ai_narrative_summary || "Optional narrative summary disabled or gateway unavailable; deterministic workflow findings govern."}
            </div>
            <div>
              <strong>Human Authority:</strong> {explain.human_decision_authority || "Human employees retain final decision authority."}
            </div>
          </div>
        </section>
      </div>

      {/* Eligibility Conditions & Policy Citations */}
      <div className="grid-2">
        <section className="card">
          <h3 className="card-title" style={{ marginBottom: 10 }}>Eligibility Assessment</h3>
          <div className="stack-md" style={{ fontSize: 13 }}>
            <div>
              <strong style={{ color: "#065f46" }}>Met ({metConds.length})</strong>
              {metConds.map((c, i) => (
                <div key={i} style={{ marginTop: 4 }}>
                  • <code>{c.rule}</code>: {c.reason}
                </div>
              ))}
            </div>
            <div>
              <strong style={{ color: "#991b1b" }}>Unmet ({unmetConds.length})</strong>
              {unmetConds.map((c, i) => (
                <div key={i} style={{ marginTop: 4 }}>
                  • <code>{c.rule}</code>: {c.reason}
                </div>
              ))}
            </div>
            <div>
              <strong style={{ color: "#92400e" }}>Unknown ({unknownConds.length})</strong>
              {unknownConds.map((c, i) => (
                <div key={i} style={{ marginTop: 4 }}>
                  • <code>{c.rule}</code>: {c.reason}
                </div>
              ))}
            </div>
            {infoNotes.length > 0 && (
              <div>
                <strong>Process / Disclosure Notes ({infoNotes.length})</strong>
                {infoNotes.map((c, i) => (
                  <div key={i} style={{ marginTop: 4, color: "var(--slate-600)" }}>
                    • <code>{c.rule}</code> ({c.condition_type}): {c.reason}
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>

        <section className="card">
          <h3 className="card-title" style={{ marginBottom: 10 }}>
            Policy RAG Citations ({policyFindings.length}) — Fictional Demo Policies
          </h3>
          {policyFindings.length === 0 ? (
            <div className="alert alert-warning">No policy passages passed retrieval threshold.</div>
          ) : (
            <div className="stack-md">
              {policyFindings.map((p, idx) => (
                <div key={idx} style={{ border: "1px solid var(--slate-200)", borderRadius: 8, padding: 10, fontSize: 12.5 }}>
                  <div style={{ fontWeight: 650, color: "var(--navy-900)" }}>
                    {p.filename} · Page {p.page}{" "}
                    {typeof p.distance === "number" && (
                      <span style={{ fontWeight: 400, color: "var(--slate-500)" }}>(distance: {p.distance.toFixed(4)})</span>
                    )}
                  </div>
                  <div style={{ marginTop: 4, color: "var(--slate-600)" }}>{p.text}</div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      {/* Payment History & Document Checklist */}
      {payments.length > 0 && (
        <section className="card">
          <h3 className="card-title" style={{ marginBottom: 10 }}>Payment History ({payments.length})</h3>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Payment ID</th>
                  <th>Period</th>
                  <th>Due Date</th>
                  <th>Paid Date</th>
                  <th>Amount Paid</th>
                  <th>Timeliness</th>
                  <th>Change Reason</th>
                </tr>
              </thead>
              <tbody>
                {payments.map((p) => (
                  <tr key={p.payment_id}>
                    <td>{p.payment_id}</td>
                    <td>#{p.period_number}</td>
                    <td>{formatDateOnly(p.due_date)}</td>
                    <td>{formatDateOnly(p.paid_date)}</td>
                    <td className="tabular-nums">{formatINR(p.amount_paid ?? p.amount)}</td>
                    <td>
                      <StatusBadge status={p.on_time ? "verified" : "expired"} label={p.on_time ? "On Time" : "Late"} />
                    </td>
                    <td>{p.payment_change_reason || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {checklist.length > 0 && (
        <section className="card">
          <h3 className="card-title" style={{ marginBottom: 10 }}>Document Checklist</h3>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Category</th>
                  <th>Submitted</th>
                  <th>Status</th>
                  <th>Document ID</th>
                  <th>Notes</th>
                </tr>
              </thead>
              <tbody>
                {checklist.map((d, i) => (
                  <tr key={i}>
                    <td style={{ fontWeight: 600 }}>{d.category}</td>
                    <td>{d.submitted === null ? "Unknown" : d.submitted ? "Yes" : "No"}</td>
                    <td>
                      <StatusBadge status={d.status || "not_checked"} />
                    </td>
                    <td>{d.document_id || "—"}</td>
                    <td style={{ fontSize: 12.5, color: "var(--slate-600)" }}>{d.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {uploadedDocs.length > 0 && (
        <section className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">Customer Uploaded Documents ({uploadedDocs.length})</h3>
              <p className="card-subtitle">
                Uploaded files start as <strong>Pending</strong>. Verify or reject with audit-logged rationale.
              </p>
            </div>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Document ID</th>
                  <th>Category / File</th>
                  <th>Status</th>
                  <th>Notes & Verification Action</th>
                </tr>
              </thead>
              <tbody>
                {uploadedDocs.map((ud) => (
                  <tr key={ud.document_id}>
                    <td><code>{ud.document_id}</code></td>
                    <td>
                      <div style={{ fontWeight: 600 }}>{ud.document_category}</div>
                      <div style={{ fontSize: 12, color: "var(--slate-500)" }}>
                        {ud.original_filename} ({Math.max(1, Math.round(ud.file_size_bytes / 1024))} KB)
                      </div>
                      <button
                        type="button"
                        className="btn btn-secondary"
                        style={{ marginTop: 6, padding: "4px 8px", fontSize: 12 }}
                        onClick={() => handleDownloadDocument(ud)}
                      >
                        Download
                      </button>
                    </td>
                    <td>
                      <StatusBadge status={ud.verification_status} />
                      {ud.verified_by && (
                        <div style={{ fontSize: 11.5, color: "var(--slate-500)", marginTop: 4 }}>
                          by {ud.verified_by}
                        </div>
                      )}
                    </td>
                    <td>
                      <input
                        className="input"
                        style={{ marginBottom: 6, fontSize: 12.5 }}
                        placeholder="Verification notes (required for reject)"
                        value={docNotes[ud.document_id] ?? ud.verification_notes ?? ""}
                        onChange={(e) =>
                          setDocNotes((prev) => ({ ...prev, [ud.document_id]: e.target.value }))
                        }
                      />
                      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                        <button
                          type="button"
                          className="btn btn-primary"
                          style={{ padding: "4px 10px", fontSize: 12 }}
                          onClick={() => handleVerifyDocument(ud.document_id, "verified")}
                        >
                          Verify
                        </button>
                        <button
                          type="button"
                          className="btn btn-danger"
                          style={{ padding: "4px 10px", fontSize: 12 }}
                          onClick={() => handleVerifyDocument(ud.document_id, "rejected")}
                        >
                          Reject
                        </button>
                        <button
                          type="button"
                          className="btn btn-secondary"
                          style={{ padding: "4px 10px", fontSize: 12 }}
                          onClick={() => handleVerifyDocument(ud.document_id, "expired")}
                        >
                          Mark Expired
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* Immutable Audit Trail */}
      <section className="card">
        <div className="card-header">
          <div>
            <h3 className="card-title">Append-Only Audit Trail ({audit.length})</h3>
            <p className="card-subtitle">Immutable agent findings, citations, and employee review events</p>
          </div>
        </div>
        {audit.length === 0 ? (
          <div className="alert alert-info">No audit events recorded yet.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Seq</th>
                  <th>Timestamp</th>
                  <th>Event</th>
                  <th>Actor</th>
                  <th>Transition</th>
                  <th>Summary</th>
                </tr>
              </thead>
              <tbody>
                {audit.map((ev) => (
                  <tr key={ev.event_id || ev.sequence_no}>
                    <td className="tabular-nums">{ev.sequence_no}</td>
                    <td>{formatDateTime(ev.timestamp)}</td>
                    <td>
                      <code>{ev.event_type}</code>
                    </td>
                    <td>
                      {ev.actor_id} ({ev.actor_role})
                    </td>
                    <td>{ev.from_status || ev.to_status ? `${ev.from_status || "—"} → ${ev.to_status || "—"}` : "—"}</td>
                    <td>{ev.summary}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
