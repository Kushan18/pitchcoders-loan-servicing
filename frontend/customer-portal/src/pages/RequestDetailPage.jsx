import React, { useCallback, useEffect, useRef, useState } from "react";
import { RequestTimeline } from "../components/RequestTimeline";
import { StatusBadge } from "../components/StatusBadge";
import { customerApi } from "../services/apiClient";
import {
  formatDateTime,
  formatINR,
  formatRequestTypeLabel,
  formatStatusText,
  getCustomerCurrentStatusSummary,
  isFinalizedStatus,
} from "../utils/formatters";

export function RequestDetailPage({ session, requestId, onBack, onUpdated }) {
  const [detail, setDetail] = useState(null);
  const [notifications, setNotifications] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [clarNote, setClarNote] = useState("");
  const [clarLoanId, setClarLoanId] = useState("");
  const [clarNewDate, setClarNewDate] = useState("");
  const [clarSubmitting, setClarSubmitting] = useState(false);
  const [clarMessage, setClarMessage] = useState("");

  const activeAbortRef = useRef(null);
  const detailSeqRef = useRef(0);

  const loadDetail = useCallback(async () => {
    if (!requestId || !session?.token) return;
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
      const [reqData, notifData] = await Promise.all([
        customerApi.getRequestDetail(session.token, requestId, controller.signal),
        customerApi.getNotifications(session.token, requestId, controller.signal),
      ]);
      if (seq !== detailSeqRef.current) return;
      setDetail(reqData);
      setNotifications(Array.isArray(notifData) ? notifData : []);
      setClarLoanId(reqData.loan_id || "");
    } catch (err) {
      if (err.name === "AbortError" || seq !== detailSeqRef.current) return;
      setError(err.message || "Unable to load request details.");
    } finally {
      if (seq === detailSeqRef.current) {
        setLoading(false);
        if (activeAbortRef.current === controller) {
          activeAbortRef.current = null;
        }
      }
    }
  }, [requestId, session?.token]);

  useEffect(() => {
    setDetail(null);
    setNotifications([]);
    setError("");
    setClarMessage("");
    loadDetail();
    return () => {
      if (activeAbortRef.current) {
        activeAbortRef.current.abort();
        activeAbortRef.current = null;
      }
    };
  }, [loadDetail]);

  const handleClarificationSubmit = async (e) => {
    e.preventDefault();
    setClarMessage("");
    setError("");

    const payload = {};
    if (clarNote.trim()) payload.customer_response = clarNote.trim();
    if (clarLoanId.trim()) payload.loan_id = clarLoanId.trim();
    if (clarNewDate) {
      payload.requested_new_date = clarNewDate;
      payload.request_date = new Date().toISOString().slice(0, 10);
    }
    if (Object.keys(payload).length === 0) {
      setError("Please enter clarification details before submitting.");
      return;
    }

    setClarSubmitting(true);
    try {
      const updated = await customerApi.submitClarification(
        session.token,
        requestId,
        payload,
        detail?.version
      );
      setDetail(updated);
      setClarNote("");
      setClarMessage("Clarification submitted and workflow resumed cleanly.");
      const notifData = await customerApi.getNotifications(session.token, requestId);
      setNotifications(Array.isArray(notifData) ? notifData : []);
      if (typeof onUpdated === "function") await onUpdated();
    } catch (err) {
      setError(err.message || "Failed to submit clarification.");
    } finally {
      setClarSubmitting(false);
    }
  };

  if (loading && !detail) {
    return <div className="card">Loading request {requestId}...</div>;
  }

  if (error && !detail) {
    return (
      <div className="stack-md">
        <div className="alert alert-danger">{error}</div>
        <button type="button" className="btn btn-secondary" onClick={onBack}>
          ← Back to My Requests
        </button>
      </div>
    );
  }

  if (!detail) return null;

  const docs = detail.document_checklist?.required_docs || [];
  const calc = detail.calculation_results || {};
  const policyFindings = detail.policy_findings || [];
  const isTerminal = isFinalizedStatus(detail.status);
  const statusSummary = getCustomerCurrentStatusSummary(detail);

  return (
    <div className="stack-lg">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <button type="button" className="btn btn-secondary" onClick={onBack}>
          ← Back to My Requests
        </button>
        <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
          <StatusBadge status={detail.status} />
          {detail.eligibility_status && <StatusBadge status={detail.eligibility_status} />}
          <span style={{ fontSize: 12, color: "var(--slate-500)" }}>v{detail.version}</span>
        </div>
      </div>

      {error && <div className="alert alert-danger">{error}</div>}
      {clarMessage && <div className="alert alert-success">{clarMessage}</div>}

      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">{formatRequestTypeLabel(detail.request_type)}</h2>
            <p className="card-subtitle">
              Request ID: <code>{detail.request_id}</code> · Loan: {detail.loan_id || "Unspecified"} · Updated{" "}
              {formatDateTime(detail.updated_at || detail.created_at)}
            </p>
          </div>
        </div>
        <RequestTimeline request={detail} />
      </section>

      {(detail.status === "awaiting_info" || detail.clarification_prompt) && (
        <section className="card" style={{ borderColor: "#f59e0b", background: "#fffbeb" }}>
          <div className="card-header">
            <div>
              <h2 className="card-title">Clarification Requested</h2>
              <p className="card-subtitle">{detail.clarification_prompt || "Please provide the missing information below."}</p>
            </div>
            <StatusBadge status="awaiting_info" />
          </div>
          <form onSubmit={handleClarificationSubmit} className="stack-md">
            <div className="grid-2">
              <div className="field">
                <label htmlFor="clar-loan">Loan ID (if requested)</label>
                <input
                  id="clar-loan"
                  className="input"
                  placeholder="e.g., LOAN-001"
                  value={clarLoanId}
                  onChange={(e) => setClarLoanId(e.target.value)}
                />
              </div>
              {detail.request_type === "payment_date_change" && (
                <div className="field">
                  <label htmlFor="clar-date">Requested New Due Date</label>
                  <input
                    id="clar-date"
                    type="date"
                    className="input"
                    value={clarNewDate}
                    onChange={(e) => setClarNewDate(e.target.value)}
                  />
                </div>
              )}
            </div>
            <div className="field">
              <label htmlFor="clar-note">Your Response</label>
              <textarea
                id="clar-note"
                rows={3}
                className="textarea"
                placeholder="Provide clarification or supporting explanation..."
                value={clarNote}
                onChange={(e) => setClarNote(e.target.value)}
              />
            </div>
            <div style={{ display: "flex", justifyContent: "flex-end" }}>
              <button type="submit" className="btn btn-primary" disabled={clarSubmitting}>
                {clarSubmitting ? "Submitting..." : "Submit Clarification & Resume"}
              </button>
            </div>
          </form>
        </section>
      )}

      <div className="grid-2">
        <section className="card">
          <h3 className="card-title" style={{ marginBottom: 10 }}>Recommendation & Explanation</h3>
          <div className={`alert alert-${statusSummary.variant}`} style={{ marginBottom: 12 }}>
            <strong>Current Status:</strong> {statusSummary.message}
          </div>
          {detail.decision && (
            <div
              className={`alert ${
                detail.decision === "approve" || detail.decision === "approved"
                  ? "alert-success"
                  : "alert-danger"
              }`}
              style={{ marginBottom: 12 }}
            >
              <strong>Final Employee Decision:</strong> {formatStatusText(detail.decision)}
              {detail.feedback && <div style={{ marginTop: 4 }}>Feedback: {detail.feedback}</div>}
            </div>
          )}
          {isTerminal ? (
            <details
              style={{
                marginBottom: 12,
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
            <div className="alert alert-info" style={{ marginBottom: 12 }}>
              <strong>AI Recommendation:</strong> {detail.recommendation || "Pending investigation"}
            </div>
          )}
          <p style={{ margin: 0, color: "var(--navy-800)" }}>
            {detail.explanation || "Investigation summary will appear once workflow stages complete."}
          </p>
        </section>

        <section className="card">
          <h3 className="card-title" style={{ marginBottom: 10 }}>Verified Account & Policy Evidence</h3>
          <div className="stack-md">
            <div>
              <div style={{ fontSize: 12, fontWeight: 650, color: "var(--slate-500)", textTransform: "uppercase" }}>
                Deterministic Calculations
              </div>
              <div style={{ fontSize: 13.5, marginTop: 4 }}>
                Calculated EMI:{" "}
                <strong className="tabular-nums">
                  {calc.calculated_emi !== undefined && calc.calculated_emi !== null
                    ? formatINR(calc.calculated_emi)
                    : "Unavailable"}
                </strong>
                {calc.payment_comparison?.difference !== undefined && (
                  <span>
                    {" "}
                    · Period Difference: <strong className="tabular-nums">{formatINR(calc.payment_comparison.difference)}</strong>
                  </span>
                )}
              </div>
            </div>

            <div>
              <div style={{ fontSize: 12, fontWeight: 650, color: "var(--slate-500)", textTransform: "uppercase" }}>
                Cited Policy Passages ({policyFindings.length})
              </div>
              {policyFindings.length === 0 ? (
                <div style={{ fontSize: 13, color: "var(--slate-500)", marginTop: 4 }}>No policy citations returned.</div>
              ) : (
                <ul style={{ margin: "6px 0 0", paddingLeft: 18, fontSize: 12.5, color: "var(--navy-800)" }}>
                  {policyFindings.map((p, idx) => (
                    <li key={idx} style={{ marginBottom: 6 }}>
                      <strong>
                        {p.filename} (p.{p.page})
                      </strong>
                      : {p.text}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </section>
      </div>

      {docs.length > 0 && (
        <section className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">Document Checklist</h3>
              <p className="card-subtitle">Policy categories cross-checked against recorded document submissions</p>
            </div>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Document Category</th>
                  <th>Applicability</th>
                  <th>Submission</th>
                  <th>Verification</th>
                  <th>Notes</th>
                </tr>
              </thead>
              <tbody>
                {docs.map((d, idx) => (
                  <tr key={idx}>
                    <td style={{ fontWeight: 600 }}>{d.category}</td>
                    <td>{d.applicability}</td>
                    <td>{d.submitted === null ? "Unknown" : d.submitted ? "Submitted" : "Missing"}</td>
                    <td>
                      <StatusBadge status={d.status || "not_checked"} />
                    </td>
                    <td style={{ fontSize: 12.5, color: "var(--slate-600)" }}>{d.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <section className="card">
        <div className="card-header">
          <div>
            <h3 className="card-title">Request Notifications ({notifications.length})</h3>
            <p className="card-subtitle">Persisted status updates for this request</p>
          </div>
        </div>
        {notifications.length === 0 ? (
          <div className="alert alert-info">No notifications recorded for this request yet.</div>
        ) : (
          <div className="stack-md">
            {notifications.map((n) => (
              <div
                key={n.notification_id}
                style={{
                  border: "1px solid var(--slate-200)",
                  borderRadius: 8,
                  padding: "10px 14px",
                  display: "flex",
                  justifyContent: "space-between",
                  gap: 12,
                }}
              >
                <div>
                  <div style={{ fontWeight: 600, fontSize: 13 }}>{n.message}</div>
                  <div style={{ fontSize: 12, color: "var(--slate-500)" }}>{formatDateTime(n.created_at)}</div>
                </div>
                <StatusBadge status={n.status_at_notification} />
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
