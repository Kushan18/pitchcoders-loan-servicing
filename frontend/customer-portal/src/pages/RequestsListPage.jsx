import React, { useState } from "react";
import { StatusBadge } from "../components/StatusBadge";
import { formatDateTime, formatRequestTypeLabel } from "../utils/formatters";

export function RequestsListPage({ overview, onOpenRequest, onNavigateNew }) {
  const requests = overview?.requests || [];
  const [statusFilter, setStatusFilter] = useState("ALL");

  const filtered =
    statusFilter === "ALL" ? requests : requests.filter((r) => r.status === statusFilter);

  return (
    <section className="card">
      <div className="card-header">
        <div>
          <h2 className="card-title">My Servicing Requests</h2>
          <p className="card-subtitle">Track every request from AI investigation through employee review</p>
        </div>
        <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
          <select
            aria-label="Filter requests by status"
            className="select"
            style={{ width: "auto" }}
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="ALL">All Statuses ({requests.length})</option>
            <option value="awaiting_info">Awaiting Info</option>
            <option value="awaiting_approval">Awaiting Approval</option>
            <option value="approved">Approved</option>
            <option value="rejected">Rejected</option>
          </select>
          <button type="button" className="btn btn-primary" onClick={onNavigateNew}>
            + Submit Request
          </button>
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="alert alert-info">No requests match the selected filter.</div>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Request ID</th>
                <th>Request Type</th>
                <th>Loan ID</th>
                <th>Eligibility Finding</th>
                <th>Workflow Status</th>
                <th>Updated</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((req) => (
                <tr key={req.request_id}>
                  <td style={{ fontFamily: "ui-monospace, monospace", fontSize: 12 }}>
                    {req.request_id}
                  </td>
                  <td style={{ fontWeight: 600 }}>{formatRequestTypeLabel(req.request_type)}</td>
                  <td>{req.loan_id || "—"}</td>
                  <td>
                    {req.eligibility_status ? <StatusBadge status={req.eligibility_status} /> : "—"}
                  </td>
                  <td>
                    <StatusBadge status={req.status} />
                  </td>
                  <td>{formatDateTime(req.updated_at || req.created_at)}</td>
                  <td>
                    <button
                      type="button"
                      className="btn btn-secondary"
                      style={{ padding: "6px 12px", fontSize: 12.5 }}
                      onClick={() => onOpenRequest(req.request_id)}
                    >
                      Open Details
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
