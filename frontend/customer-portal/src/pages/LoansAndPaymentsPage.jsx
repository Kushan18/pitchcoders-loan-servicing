import React, { useState } from "react";
import { StatusBadge } from "../components/StatusBadge";
import { formatDateOnly, formatINR, formatStatusText } from "../utils/formatters";

export function LoansAndPaymentsPage({ overview }) {
  const loans = overview?.loans || [];
  const payments = overview?.payment_history || [];
  const documents = overview?.document_summary?.documents || [];
  const [selectedLoanFilter, setSelectedLoanFilter] = useState("ALL");

  const filteredPayments =
    selectedLoanFilter === "ALL"
      ? payments
      : payments.filter((p) => p.loan_id === selectedLoanFilter);

  return (
    <div className="stack-lg">
      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Loan Account Details</h2>
            <p className="card-subtitle">Authoritative loan terms and deterministic EMI calculation</p>
          </div>
        </div>
        {loans.length === 0 ? (
          <div className="alert alert-info">No loan accounts found for this customer.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Loan ID</th>
                  <th>Type</th>
                  <th>Principal</th>
                  <th>Rate (p.a.)</th>
                  <th>Term</th>
                  <th>Calculated EMI</th>
                  <th>Next Due Date</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {loans.map((l) => (
                  <tr key={l.loan_id}>
                    <td style={{ fontWeight: 650 }}>{l.loan_id}</td>
                    <td>{formatStatusText(l.loan_type)}</td>
                    <td className="tabular-nums">{formatINR(l.principal)}</td>
                    <td className="tabular-nums">{l.annual_rate}%</td>
                    <td className="tabular-nums">{l.term_months} mo</td>
                    <td className="tabular-nums" style={{ fontWeight: 650 }}>
                      {formatINR(l.calculated_emi ?? l.stated_emi)}
                    </td>
                    <td>{l.original_due_date || "—"}</td>
                    <td>
                      <StatusBadge status={l.status || "active"} />
                    </td>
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
            <h2 className="card-title">Payment History</h2>
            <p className="card-subtitle">Recorded EMI installments, due dates, and payment-change notes</p>
          </div>
          {loans.length > 1 && (
            <select
              aria-label="Filter payments by loan"
              className="select"
              style={{ width: "auto" }}
              value={selectedLoanFilter}
              onChange={(e) => setSelectedLoanFilter(e.target.value)}
            >
              <option value="ALL">All Loans ({payments.length})</option>
              {loans.map((l) => (
                <option key={l.loan_id} value={l.loan_id}>
                  {l.loan_id}
                </option>
              ))}
            </select>
          )}
        </div>
        {filteredPayments.length === 0 ? (
          <div className="alert alert-info">No payment history records found for the selected loan.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Payment ID</th>
                  <th>Loan ID</th>
                  <th>Period</th>
                  <th>Due Date</th>
                  <th>Paid Date</th>
                  <th>Scheduled EMI</th>
                  <th>Amount Paid</th>
                  <th>Timeliness</th>
                  <th>Change Reason</th>
                </tr>
              </thead>
              <tbody>
                {filteredPayments.map((p) => (
                  <tr key={p.payment_id}>
                    <td style={{ fontWeight: 600 }}>{p.payment_id}</td>
                    <td>{p.loan_id}</td>
                    <td className="tabular-nums">#{p.period_number}</td>
                    <td>{formatDateOnly(p.due_date)}</td>
                    <td>{formatDateOnly(p.paid_date)}</td>
                    <td className="tabular-nums">{formatINR(p.emi_amount)}</td>
                    <td className="tabular-nums" style={{ fontWeight: 650 }}>
                      {formatINR(p.amount_paid)}
                    </td>
                    <td>
                      <StatusBadge
                        status={p.on_time ? "verified" : "expired"}
                        label={p.on_time ? "On Time" : "Late"}
                      />
                    </td>
                    <td>
                      {p.payment_change_reason ? (
                        <span>
                          {p.payment_change_reason} (
                          {p.payment_change_evidence === true
                            ? "Evidence on file"
                            : p.payment_change_evidence === false
                              ? "No evidence"
                              : "Pending evidence"}
                          )
                        </span>
                      ) : (
                        "—"
                      )}
                    </td>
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
            <h2 className="card-title">Submitted Documents</h2>
            <p className="card-subtitle">Verification and 6-month policy expiry status from document records</p>
          </div>
        </div>
        {documents.length === 0 ? (
          <div className="alert alert-info">No document submissions recorded yet.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Document ID</th>
                  <th>Loan ID</th>
                  <th>Category</th>
                  <th>Submitted</th>
                  <th>Expiry Date</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {documents.map((doc) => (
                  <tr key={doc.document_id}>
                    <td style={{ fontWeight: 600 }}>{doc.document_id}</td>
                    <td>{doc.loan_id}</td>
                    <td>{doc.document_category}</td>
                    <td>{formatDateOnly(doc.submission_date)}</td>
                    <td>{formatDateOnly(doc.expiry_date)}</td>
                    <td>
                      <StatusBadge status={doc.verification_status} />
                    </td>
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
