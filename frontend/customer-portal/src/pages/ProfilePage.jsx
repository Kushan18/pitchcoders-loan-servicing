import React from "react";
import { formatDateOnly, formatINR, formatStatusText } from "../utils/formatters";

export function ProfilePage({ overview, session }) {
  const customer = overview?.customer;

  return (
    <section className="card">
      <div className="card-header">
        <div>
          <h2 className="card-title">Customer Profile</h2>
          <p className="card-subtitle">Verified profile information retrieved from synthetic banking records</p>
        </div>
      </div>

      {!customer ? (
        <div className="alert alert-warning">Customer profile data is unavailable.</div>
      ) : (
        <div className="grid-2">
          <div className="stack-md">
            <div>
              <div className="metric-label">Full Name</div>
              <div style={{ fontSize: 15, fontWeight: 650 }}>{customer.full_name}</div>
            </div>
            <div>
              <div className="metric-label">Customer ID</div>
              <div style={{ fontSize: 14, fontFamily: "ui-monospace, monospace" }}>{customer.customer_id}</div>
            </div>
            <div>
              <div className="metric-label">Email</div>
              <div>{customer.email}</div>
            </div>
            <div>
              <div className="metric-label">Phone</div>
              <div>{customer.phone}</div>
            </div>
          </div>

          <div className="stack-md">
            <div>
              <div className="metric-label">Employment Type</div>
              <div>{formatStatusText(customer.employment_type)}</div>
            </div>
            <div>
              <div className="metric-label">Annual Income</div>
              <div className="tabular-nums" style={{ fontWeight: 650 }}>
                {formatINR(customer.annual_income)}
              </div>
            </div>
            <div>
              <div className="metric-label">City</div>
              <div>{customer.city}</div>
            </div>
            <div>
              <div className="metric-label">Customer Since</div>
              <div>{formatDateOnly(customer.created_date)}</div>
            </div>
            <div>
              <div className="metric-label">Active Session Role</div>
              <div>
                {session?.role} (Actor: <code>{session?.actorId}</code>)
              </div>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
