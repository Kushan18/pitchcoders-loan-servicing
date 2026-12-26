import React from "react";
import { LoanProgressCard } from "../components/LoanProgressCard";
import { StatusBadge } from "../components/StatusBadge";
import {
  OFFICIAL_REQUEST_TYPES,
  formatDateTime,
  formatINR,
  formatRequestTypeLabel,
  isFinalizedStatus,
} from "../utils/formatters";

export function DashboardOverviewPage({ overview, onSelectRequestType, onOpenRequest, onNavigate }) {
  const customer = overview?.customer;
  const loans = overview?.loans || [];
  const requests = overview?.requests || [];
  const notifications = overview?.notifications || [];
  const docSummary = overview?.document_summary;

  const totalPrincipal = loans.reduce((sum, l) => sum + Number(l.principal || 0), 0);
  const totalEmi = loans.reduce((sum, l) => sum + Number(l.calculated_emi ?? l.stated_emi ?? 0), 0);
  const awaitingClarification = requests.filter((r) => r.status === "awaiting_info").length;
  const openRequestsCount = requests.filter((r) => !isFinalizedStatus(r.status)).length;
  const approvedCount = requests.filter((r) => r.status === "approved").length;
  const rejectedCount = requests.filter((r) => r.status === "rejected").length;
  const resolvedCount = requests.filter((r) => r.status === "resolved").length;

  return (
    <div className="stack-lg">
      {loans.length === 0 && (
        <div className="alert alert-warning" role="alert">
          <strong>No eligible loan linked:</strong> Your profile currently has no active loan
          accounts on file. Loan-servicing request submission is unavailable.
        </div>
      )}
      {awaitingClarification > 0 && (
        <div className="alert alert-warning">
          <strong>Action needed:</strong> You have {awaitingClarification} request(s) awaiting your
          clarification. Open <em>My Requests</em> to respond and resume processing.
        </div>
      )}

      <section className="grid-4" aria-label="Account summary metrics">
        <div className="metric-card">
          <div className="metric-label">Active Loans</div>
          <div className="metric-value tabular-nums">{loans.length}</div>
          <div className="metric-hint">
            {loans.length === 0 ? "No active loans on file" : `${loans.map((l) => l.loan_id).join(", ")}`}
          </div>
        </div>
        <div className="metric-card">
          <div className="metric-label">Total Principal</div>
          <div className="metric-value tabular-nums">
            {loans.length > 0 ? formatINR(totalPrincipal) : "₹0.00"}
          </div>
          <div className="metric-hint">From verified loan accounts</div>
        </div>
        <div className="metric-card">
          <div className="metric-label">Monthly EMI Total</div>
          <div className="metric-value tabular-nums">
            {loans.length > 0 ? formatINR(totalEmi) : "₹0.00"}
          </div>
          <div className="metric-hint">Deterministic Python calculation</div>
        </div>
        <div className="metric-card">
          <div className="metric-label">Open Requests</div>
          <div className="metric-value tabular-nums">{openRequestsCount}</div>
          <div className="metric-hint">
            {approvedCount} approved · {rejectedCount} rejected
            {resolvedCount > 0 ? ` · ${resolvedCount} resolved` : ""} · {requests.length} total
          </div>
        </div>
      </section>

      <LoanProgressCard loans={loans} paymentHistory={overview?.payment_history || []} />

      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">How Can We Help With Your Loan?</h2>
            <p className="card-subtitle">
              Select one of the five official servicing workflows to start an evidence-backed investigation.
            </p>
          </div>
        </div>
        <div className="grid-3">
          {OFFICIAL_REQUEST_TYPES.map((rt) => (
            <button
              key={rt.id}
              type="button"
              className="option-card"
              disabled={loans.length === 0}
              style={loans.length === 0 ? { opacity: 0.55, cursor: "not-allowed" } : undefined}
              onClick={() => onSelectRequestType(rt.id)}
            >
              <div style={{ fontSize: 13.5, fontWeight: 700, color: "var(--navy-900)" }}>{rt.title}</div>
              <div style={{ fontSize: 12.5, fontWeight: 600, color: "var(--teal-700)", marginTop: 4 }}>
                “{rt.question}”
              </div>
              <div style={{ fontSize: 12.5, color: "var(--slate-500)", marginTop: 6 }}>{rt.description}</div>
            </button>
          ))}
        </div>
      </section>

      <div className="grid-2">
        <section className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Loan Accounts</h2>
              <p className="card-subtitle">Account summary for {customer?.full_name || "Customer"}</p>
            </div>
            <button type="button" className="btn btn-secondary" onClick={() => onNavigate("loans")}>
              View Payments
            </button>
          </div>
          {loans.length === 0 ? (
            <div className="alert alert-info">No loan accounts are currently linked to this customer profile.</div>
          ) : (
            <div className="stack-md">
              {loans.map((loan) => (
                <div
                  key={loan.loan_id}
                  style={{
                    border: "1px solid var(--slate-200)",
                    borderRadius: 10,
                    padding: 14,
                    display: "flex",
                    justifyContent: "space-between",
                    gap: 12,
                    alignItems: "center",
                  }}
                >
                  <div>
                    <div style={{ fontWeight: 700, color: "var(--navy-900)" }}>
                      {loan.loan_id} · {formatStatusTextLabel(loan.loan_type)}
                    </div>
                    <div style={{ fontSize: 12.5, color: "var(--slate-500)", marginTop: 2 }}>
                      Principal {formatINR(loan.principal)} · {loan.annual_rate}% p.a. · {loan.term_months} mo · Due{" "}
                      {loan.original_due_date || "—"}
                    </div>
                  </div>
                  <div style={{ textAlign: "right" }}>
                    <div className="tabular-nums" style={{ fontWeight: 700, fontSize: 15 }}>
                      {formatINR(loan.calculated_emi ?? loan.stated_emi)}
                    </div>
                    <div style={{ fontSize: 11.5, color: "var(--slate-500)" }}>Monthly EMI</div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Recent Servicing Requests</h2>
              <p className="card-subtitle">Live status tracked in backend workflow database</p>
            </div>
            <button type="button" className="btn btn-secondary" onClick={() => onNavigate("requests")}>
              View All
            </button>
          </div>
          {requests.length === 0 ? (
            <div className="alert alert-info">
              You have not submitted any servicing requests yet. Choose a request type above to begin.
            </div>
          ) : (
            <div className="stack-md">
              {requests.slice(0, 4).map((req) => (
                <div
                  key={req.request_id}
                  style={{
                    border: "1px solid var(--slate-200)",
                    borderRadius: 10,
                    padding: 12,
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    gap: 10,
                  }}
                >
                  <div>
                    <div style={{ fontWeight: 650, color: "var(--navy-900)" }}>
                      {formatRequestTypeLabel(req.request_type)}
                    </div>
                    <div style={{ fontSize: 12, color: "var(--slate-500)" }}>
                      {req.request_id} · {formatDateTime(req.updated_at || req.created_at)}
                    </div>
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <StatusBadge status={req.status} />
                    <button
                      type="button"
                      className="btn btn-secondary"
                      style={{ padding: "5px 10px", fontSize: 12 }}
                      onClick={() => onOpenRequest(req.request_id)}
                    >
                      Details
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}

function formatStatusTextLabel(value) {
  if (!value) return "Loan";
  return String(value)
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}
