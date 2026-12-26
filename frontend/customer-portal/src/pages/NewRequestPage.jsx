import React, { useEffect, useState } from "react";
import { customerApi } from "../services/apiClient";
import { OFFICIAL_REQUEST_TYPES, formatINR } from "../utils/formatters";
import { StatusBadge } from "../components/StatusBadge";

export function NewRequestPage({ session, overview, initialRequestType, onSubmitted, onOpenRequest }) {
  const loans = overview?.loans || [];
  const hasLoans = loans.length > 0;
  const [requestType, setRequestType] = useState(initialRequestType || "loan_modification");
  const [loanId, setLoanId] = useState(loans[0]?.loan_id || "");
  const [customerNotes, setCustomerNotes] = useState("");
  const [requestedNewDate, setRequestedNewDate] = useState("");
  const [requestDate, setRequestDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [createdRequest, setCreatedRequest] = useState(null);

  useEffect(() => {
    if (initialRequestType) {
      setRequestType(initialRequestType);
    }
  }, [initialRequestType]);

  useEffect(() => {
    if (!loanId && loans.length > 0) {
      setLoanId(loans[0].loan_id);
    }
  }, [loans, loanId]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    setCreatedRequest(null);

    if (!hasLoans) {
      setError("No eligible loan is linked to your account. Loan-servicing request submission is unavailable.");
      return;
    }
    if (requestType !== "documents_needed" && loans.length > 0 && !loanId) {
      setError("Please select a loan account for this request.");
      return;
    }
    if (requestType === "payment_date_change" && (!requestedNewDate || !requestDate)) {
      setError("Please specify both your request date and requested new payment due date.");
      return;
    }

    const context = {};
    if (loanId) context.loan_id = loanId;
    if (customerNotes.trim()) context.customer_note = customerNotes.trim();
    if (requestType === "payment_date_change") {
      context.requested_new_date = requestedNewDate;
      context.request_date = requestDate;
    }

    const idemKey =
      typeof crypto !== "undefined" && crypto.randomUUID
        ? `portal-${crypto.randomUUID()}`
        : `portal-${Date.now()}-${Math.random().toString(16).slice(2)}`;

    setSubmitting(true);
    try {
      const created = await customerApi.submitRequest(
        session.token,
        {
          customer_id: session.customerId,
          request_type: requestType,
          context,
        },
        idemKey
      );
      setCreatedRequest(created);
      if (typeof onSubmitted === "function") {
        await onSubmitted();
      }
    } catch (err) {
      setError(err.message || "Failed to submit servicing request.");
    } finally {
      setSubmitting(false);
    }
  };

  if (!hasLoans) {
    return (
      <div className="stack-lg">
        <section className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Request Submission Unavailable</h2>
              <p className="card-subtitle">Customer ID: <code>{session.customerId}</code></p>
            </div>
          </div>
          <div className="alert alert-warning" role="alert">
            <strong>No eligible loan is linked to this account.</strong> Loan-servicing requests
            can only be submitted for active linked loans. If you believe this is an error, please
            contact your branch.
          </div>
        </section>
      </div>
    );
  }

  return (
    <div className="stack-lg">
      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">1. Choose Servicing Request Type</h2>
            <p className="card-subtitle">All five official customer workflows are routed through AI investigation and human review.</p>
          </div>
        </div>
        <div className="grid-3">
          {OFFICIAL_REQUEST_TYPES.map((rt) => (
            <button
              key={rt.id}
              type="button"
              className={`option-card ${requestType === rt.id ? "selected" : ""}`}
              onClick={() => setRequestType(rt.id)}
            >
              <div style={{ fontWeight: 700, color: "var(--navy-900)" }}>{rt.title}</div>
              <div style={{ fontSize: 12.5, fontWeight: 600, color: "var(--teal-700)", marginTop: 4 }}>
                {rt.question}
              </div>
              <div style={{ fontSize: 12, color: "var(--slate-500)", marginTop: 6 }}>{rt.description}</div>
            </button>
          ))}
        </div>
      </section>

      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">2. Request Context & Submission</h2>
            <p className="card-subtitle">Provide loan selection and supporting details for accurate evaluation.</p>
          </div>
        </div>

        {error && (
          <div className="alert alert-danger" style={{ marginBottom: 16 }} role="alert">
            {error}
          </div>
        )}

        {createdRequest && (
          <div className="alert alert-success" style={{ marginBottom: 16 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
              <div>
                <strong>Request submitted:</strong> Reference ID <code>{createdRequest.request_id}</code> · Status{" "}
                <StatusBadge status={createdRequest.status} />
                <div style={{ marginTop: 4, fontSize: 12.5 }}>
                  {createdRequest.recommendation}
                </div>
              </div>
              <button
                type="button"
                className="btn btn-dark"
                onClick={() => onOpenRequest(createdRequest.request_id)}
              >
                Track Request Details
              </button>
            </div>
          </div>
        )}

        <form onSubmit={handleSubmit} className="stack-md">
          <div className="grid-2">
            <div className="field">
              <label htmlFor="req-customer-id">Customer ID</label>
              <input id="req-customer-id" className="input" value={session.customerId} disabled />
            </div>

            <div className="field">
              <label htmlFor="req-loan-id">
                Loan Account {requestType === "documents_needed" ? "(Optional)" : "(Required if available)"}
              </label>
              {loans.length > 0 ? (
                <select
                  id="req-loan-id"
                  className="select"
                  value={loanId}
                  onChange={(e) => setLoanId(e.target.value)}
                >
                  {requestType === "documents_needed" && <option value="">No specific loan</option>}
                  {loans.map((l) => (
                    <option key={l.loan_id} value={l.loan_id}>
                      {l.loan_id} — {l.loan_type} ({formatINR(l.principal)}, EMI {formatINR(l.calculated_emi ?? l.stated_emi)})
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  id="req-loan-id"
                  className="input"
                  placeholder="No loans linked to this customer"
                  value={loanId}
                  onChange={(e) => setLoanId(e.target.value)}
                />
              )}
            </div>
          </div>

          {requestType === "payment_date_change" && (
            <div className="grid-2">
              <div className="field">
                <label htmlFor="req-date">Request Submission Date</label>
                <input
                  id="req-date"
                  type="date"
                  className="input"
                  value={requestDate}
                  onChange={(e) => setRequestDate(e.target.value)}
                  required
                />
              </div>
              <div className="field">
                <label htmlFor="req-new-date">Requested New Due Date (≥ 15 days after current due date)</label>
                <input
                  id="req-new-date"
                  type="date"
                  className="input"
                  value={requestedNewDate}
                  onChange={(e) => setRequestedNewDate(e.target.value)}
                  required
                />
              </div>
            </div>
          )}

          <div className="field">
            <label htmlFor="req-notes">Additional Details / Reason (Optional)</label>
            <textarea
              id="req-notes"
              rows={3}
              className="textarea"
              placeholder="Explain any context for the Loan Servicing Agent and Relationship Manager..."
              value={customerNotes}
              onChange={(e) => setCustomerNotes(e.target.value)}
            />
          </div>

          <div style={{ display: "flex", justifyContent: "flex-end", gap: 10 }}>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? "Running AI Investigation..." : "Submit Loan Servicing Request"}
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}
