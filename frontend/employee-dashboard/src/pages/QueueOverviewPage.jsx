import React, { useMemo, useState } from "react";
import { StatusBadge } from "../components/StatusBadge";
import { REQUEST_TYPE_LABELS, formatDateTime, formatRequestType, isFinalizedStatus } from "../utils/formatters";

export function QueueOverviewPage({ requests, allRequests, mode, session, onOpenRequest }) {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [typeFilter, setTypeFilter] = useState("ALL");
  const [escalationOnly, setEscalationOnly] = useState(false);

  const sourceList = useMemo(
    () => (mode === "queue" ? requests.filter((r) => !isFinalizedStatus(r.status)) : allRequests),
    [mode, requests, allRequests]
  );

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return sourceList.filter((r) => {
      if (statusFilter === "finalized" && !isFinalizedStatus(r.status)) return false;
      if (statusFilter !== "ALL" && statusFilter !== "finalized" && r.status !== statusFilter) return false;
      if (typeFilter !== "ALL" && r.request_type !== typeFilter) return false;
      if (escalationOnly && !r.escalation_required) return false;
      if (!q) return true;
      return (
        String(r.request_id || "").toLowerCase().includes(q) ||
        String(r.customer_id || "").toLowerCase().includes(q) ||
        String(r.loan_id || "").toLowerCase().includes(q) ||
        String(r.request_type || "").toLowerCase().includes(q)
      );
    });
  }, [sourceList, search, statusFilter, typeFilter, escalationOnly]);

  const pendingLsaCount = allRequests.filter(
    (r) => r.status === "awaiting_approval" && !r.lsa_review_completed
  ).length;
  const pendingRmCount = allRequests.filter(
    (r) => r.status === "awaiting_approval" && r.lsa_review_completed
  ).length;
  const escalatedCount = allRequests.filter((r) => r.escalation_required).length;
  const approvedCount = allRequests.filter((r) => r.status === "approved").length;
  const rejectedCount = allRequests.filter((r) => r.status === "rejected").length;
  const resolvedCount = allRequests.filter((r) => r.status === "resolved").length;
  const finalizedCount = allRequests.filter((r) => isFinalizedStatus(r.status)).length;

  return (
    <div className="stack-lg">
      <section className="grid-4" aria-label="Employee queue overview metrics">
        <div className="metric-card">
          <div className="metric-label">Pending LSA Review</div>
          <div className="metric-value tabular-nums">{pendingLsaCount}</div>
          <div className="metric-hint">Mandatory Stage 1 human review</div>
        </div>
        <div className="metric-card">
          <div className="metric-label">Pending RM Decision</div>
          <div className="metric-value tabular-nums">{pendingRmCount}</div>
          <div className="metric-hint">Ready for Relationship Manager</div>
        </div>
        <div className="metric-card">
          <div className="metric-label">Escalated Cases</div>
          <div className="metric-value tabular-nums">{escalatedCount}</div>
          <div className="metric-hint">Missing policy or manual flags</div>
        </div>
        <div className="metric-card">
          <div className="metric-label">Final Decisions</div>
          <div className="metric-value tabular-nums">{finalizedCount}</div>
          <div className="metric-hint">
            {approvedCount} Approved · {rejectedCount} Rejected
            {resolvedCount > 0 ? ` · ${resolvedCount} Resolved` : ""} ({allRequests.length} total)
          </div>
        </div>
      </section>

      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">
              {mode === "queue" ? "Pending Review Queue" : "All Servicing Requests"} ({filtered.length})
            </h2>
            <p className="card-subtitle">
              Signed in as <strong>{session?.actorId}</strong> ({session?.role}). Select a request to inspect evidence and act.
            </p>
          </div>
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
            <input
              aria-label="Search requests"
              className="input"
              style={{ width: 220 }}
              placeholder="Search Request, Customer, Loan ID..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <select
              aria-label="Filter by request type"
              className="select"
              style={{ width: "auto" }}
              value={typeFilter}
              onChange={(e) => setTypeFilter(e.target.value)}
            >
              <option value="ALL">All Types</option>
              {Object.entries(REQUEST_TYPE_LABELS).map(([k, label]) => (
                <option key={k} value={k}>
                  {label}
                </option>
              ))}
            </select>
            <select
              aria-label="Filter by status"
              className="select"
              style={{ width: "auto" }}
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="ALL">All Statuses</option>
              <option value="awaiting_approval">Awaiting Approval</option>
              <option value="awaiting_info">Awaiting Info</option>
              <option value="finalized">Final Decisions (Approved / Rejected / Resolved)</option>
              <option value="approved">Approved</option>
              <option value="rejected">Rejected</option>
              <option value="resolved">Resolved</option>
            </select>
            <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 12.5, fontWeight: 600 }}>
              <input
                type="checkbox"
                checked={escalationOnly}
                onChange={(e) => setEscalationOnly(e.target.checked)}
              />
              Escalated only
            </label>
          </div>
        </div>

        {filtered.length === 0 ? (
          <div className="alert alert-info">No requests match the current filters.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Request ID</th>
                  <th>Customer / Loan</th>
                  <th>Request Type</th>
                  <th>Eligibility</th>
                  <th>Review Stage</th>
                  <th>Status</th>
                  <th>Updated</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((req) => (
                  <tr key={req.request_id}>
                    <td style={{ fontFamily: "ui-monospace, monospace", fontSize: 12 }}>
                      {req.request_id}
                      {req.escalation_required && (
                        <div style={{ marginTop: 4 }}>
                          <StatusBadge status="danger" label="Escalated" />
                        </div>
                      )}
                    </td>
                    <td>
                      <div style={{ fontWeight: 650 }}>{req.customer_id}</div>
                      <div style={{ fontSize: 12, color: "var(--slate-500)" }}>{req.loan_id || "No loan specified"}</div>
                    </td>
                    <td>{formatRequestType(req.request_type)}</td>
                    <td>{req.eligibility_status ? <StatusBadge status={req.eligibility_status} /> : "—"}</td>
                    <td>
                      <StatusBadge status={req.review_stage || "not_started"} />
                    </td>
                    <td>
                      <StatusBadge status={req.status} />
                    </td>
                    <td>{formatDateTime(req.updated_at || req.created_at)}</td>
                    <td>
                      {isFinalizedStatus(req.status) ? (
                        <button
                          type="button"
                          className="btn btn-secondary"
                          style={{ padding: "6px 12px", fontSize: 12.5 }}
                          onClick={() => onOpenRequest(req.request_id)}
                        >
                          View Record
                        </button>
                      ) : (
                        <button
                          type="button"
                          className="btn btn-primary"
                          style={{ padding: "6px 12px", fontSize: 12.5 }}
                          onClick={() => onOpenRequest(req.request_id)}
                        >
                          Investigate
                        </button>
                      )}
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
