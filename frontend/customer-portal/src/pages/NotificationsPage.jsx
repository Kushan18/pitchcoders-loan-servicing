import React from "react";
import { StatusBadge } from "../components/StatusBadge";
import { formatDateTime } from "../utils/formatters";

export function NotificationsPage({ overview, onOpenRequest }) {
  const notifications = overview?.notifications || [];

  return (
    <section className="card">
      <div className="card-header">
        <div>
          <h2 className="card-title">Notifications Center</h2>
          <p className="card-subtitle">Real-time persisted status updates across all your servicing requests</p>
        </div>
      </div>

      {notifications.length === 0 ? (
        <div className="alert alert-info">You have no notifications yet.</div>
      ) : (
        <div className="stack-md">
          {notifications.map((n) => (
            <div
              key={n.notification_id}
              style={{
                border: "1px solid var(--slate-200)",
                borderRadius: 10,
                padding: 14,
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                gap: 12,
              }}
            >
              <div>
                <div style={{ fontWeight: 650, color: "var(--navy-900)" }}>{n.message}</div>
                <div style={{ fontSize: 12, color: "var(--slate-500)", marginTop: 2 }}>
                  Request <code>{n.request_id}</code> · {formatDateTime(n.created_at)}
                </div>
              </div>
              <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                <StatusBadge status={n.status_at_notification} />
                <button
                  type="button"
                  className="btn btn-secondary"
                  style={{ padding: "5px 10px", fontSize: 12 }}
                  onClick={() => onOpenRequest(n.request_id)}
                >
                  View Request
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
