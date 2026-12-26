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

const DOCUMENT_CATEGORIES = [
  "Customer ID proof",
  "Address proof",
  "Latest 3 months salary slips",
  "Form 16 / IT return acknowledgment",
  "Bank statement showing income flow",
  "Current loan statement",
  "EMI payment history",
  "Property documents",
  "Valuation report",
];

function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result || "");
      const idx = result.indexOf(",");
      resolve(idx >= 0 ? result.slice(idx + 1) : result);
    };
    reader.onerror = () => reject(new Error("Could not read selected file."));
    reader.readAsDataURL(file);
  });
}

export function RequestDetailPage({ session, requestId, onBack, onUpdated, onUnauthorized }) {
  const [detail, setDetail] = useState(null);
  const [notifications, setNotifications] = useState([]);
  const [uploadedDocs, setUploadedDocs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [clarNote, setClarNote] = useState("");
  const [clarLoanId, setClarLoanId] = useState("");
  const [clarNewDate, setClarNewDate] = useState("");
  const [clarSubmitting, setClarSubmitting] = useState(false);
  const [clarMessage, setClarMessage] = useState("");

  // Document upload state
  const [uploadCategory, setUploadCategory] = useState(DOCUMENT_CATEGORIES[0]);
  const [uploadFile, setUploadFile] = useState(null);
  const [uploadSubmitting, setUploadSubmitting] = useState(false);
  const [uploadMsg, setUploadMsg] = useState("");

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
      const [reqData, notifData, docData] = await Promise.all([
        customerApi.getRequestDetail(session.token, requestId, controller.signal),
        customerApi.getNotifications(session.token, requestId, controller.signal),
        customerApi.listDocuments(session.token, { request_id: requestId }, controller.signal).catch(() => []),
      ]);
      if (seq !== detailSeqRef.current) return;
      setDetail(reqData);
      setNotifications(Array.isArray(notifData) ? notifData : []);
      setUploadedDocs(Array.isArray(docData) ? docData : []);
      setClarLoanId(reqData.loan_id || "");
    } catch (err) {
      if (err.name === "AbortError" || seq !== detailSeqRef.current) return;
      if (err.status === 401 && typeof onUnauthorized === "function") {
        onUnauthorized(err.message);
        return;
      }
      setError(err.message || "Unable to load request details.");
    } finally {
      if (seq === detailSeqRef.current) {
        setLoading(false);
        if (activeAbortRef.current === controller) {
          activeAbortRef.current = null;
        }
      }
    }
  }, [requestId, session?.token, onUnauthorized]);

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
      if (err.status === 401 && typeof onUnauthorized === "function") {
        onUnauthorized(err.message);
        return;
      }
      setError(err.message || "Failed to submit clarification.");
    } finally {
      setClarSubmitting(false);
    }
  };

  const handleDocumentUpload = async (e) => {
    e.preventDefault();
    setUploadMsg("");
    setError("");
    if (!uploadFile) {
      setError("Please choose a PDF, PNG, or JPEG file to upload.");
      return;
    }
    if (uploadFile.size > 10 * 1024 * 1024) {
      setError("Selected file exceeds the 10 MB maximum upload limit.");
      return;
    }
    setUploadSubmitting(true);
    try {
      const contentBase64 = await fileToBase64(uploadFile);
      const created = await customerApi.uploadDocument(session.token, {
        customer_id: session.customerId,
        loan_id: detail?.loan_id || null,
        request_id: requestId,
        document_category: uploadCategory,
        filename: uploadFile.name,
        content_type: uploadFile.type || null,
        content_base64: contentBase64,
      });
      setUploadedDocs((prev) => [created, ...prev]);
      setUploadFile(null);
      setUploadMsg(
        `Uploaded '${created.original_filename}' (${created.document_id}). Status is 'pending' — an employee must verify it.`
      );
    } catch (err) {
      if (err.status === 401 && typeof onUnauthorized === "function") {
        onUnauthorized(err.message);
        return;
      }
      setError(err.message || "Document upload failed.");
    } finally {
      setUploadSubmitting(false);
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
          {(detail.decision === "approved" || detail.decision === "rejected") && (
            <div
              className={`alert ${detail.decision === "approved" ? "alert-success" : "alert-danger"}`}
              style={{ marginBottom: 12 }}
            >
              <strong>Final Employee Decision:</strong> {formatStatusText(detail.decision)}
              {detail.feedback && <div style={{ marginTop: 4 }}>Feedback: {detail.feedback}</div>}
            </div>
          )}
          {!isTerminal && detail.escalation_required && (
            <div className="alert alert-warning" style={{ marginBottom: 12 }}>
              <strong>Under Escalated Review:</strong> Your request has been flagged for senior employee review. No final decision has been recorded yet.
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
                Cited Policy Passages ({policyFindings.length}) — Fictional Demo Policies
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
            <h3 className="card-title">Supporting Document Upload</h3>
            <p className="card-subtitle">
              Upload PDF, PNG, or JPEG documents (max 10 MB). Uploaded files remain <strong>Pending</strong> until verified by an authorized employee.
            </p>
          </div>
        </div>
        {uploadMsg && (
          <div className="alert alert-success" style={{ marginBottom: 12 }}>
            {uploadMsg}
          </div>
        )}
        <form onSubmit={handleDocumentUpload} className="stack-md" style={{ marginBottom: uploadedDocs.length > 0 ? 16 : 0 }}>
          <div className="grid-2">
            <div className="field">
              <label htmlFor="doc-upload-category">Document Category</label>
              <select
                id="doc-upload-category"
                className="select"
                value={uploadCategory}
                onChange={(e) => setUploadCategory(e.target.value)}
              >
                {DOCUMENT_CATEGORIES.map((cat) => (
                  <option key={cat} value={cat}>
                    {cat}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="doc-upload-file">Select File (.pdf, .png, .jpg)</label>
              <input
                id="doc-upload-file"
                type="file"
                accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg"
                className="input"
                onChange={(e) => setUploadFile(e.target.files?.[0] || null)}
              />
            </div>
          </div>
          <div style={{ display: "flex", justifyContent: "flex-end" }}>
            <button type="submit" className="btn btn-primary" disabled={uploadSubmitting}>
              {uploadSubmitting ? "Uploading..." : "Upload Document"}
            </button>
          </div>
        </form>
        {uploadedDocs.length > 0 && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Document ID</th>
                  <th>Category</th>
                  <th>Filename</th>
                  <th>Verification</th>
                  <th>Uploaded</th>
                </tr>
              </thead>
              <tbody>
                {uploadedDocs.map((ud) => (
                  <tr key={ud.document_id}>
                    <td><code>{ud.document_id}</code></td>
                    <td>{ud.document_category}</td>
                    <td>{ud.original_filename}</td>
                    <td><StatusBadge status={ud.verification_status} /></td>
                    <td>{formatDateTime(ud.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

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
