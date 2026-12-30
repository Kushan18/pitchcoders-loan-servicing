import React from "react";
import { TopNav } from "../components/TopNav";
import "../styles/dashboardBackground.css";

export function PortalLayout({
  activePage,
  onNavigate,
  customer,
  session,
  notificationCount,
  requestCount,
  onRefresh,
  loading,
  onLogout,
  title,
  subtitle,
  children,
}) {
  return (
    <div className="app-shell">
      <TopNav
        activePage={activePage}
        onNavigate={onNavigate}
        customer={customer}
        session={session}
        requestCount={requestCount}
        notificationCount={notificationCount}
        onLogout={onLogout}
      />

      <div className="main-col">
        <div className="page-header">
          <div className="page-header-inner">
            <div>
              <h1>{title}</h1>
              {subtitle && <p className="page-header-sub">{subtitle}</p>}
            </div>
            <div className="page-header-actions">
              <button
                type="button"
                className="btn btn-secondary"
                onClick={onRefresh}
                disabled={loading}
              >
                {loading ? "Syncing..." : "Refresh Data"}
              </button>
            </div>
          </div>
        </div>

        <main className="content-area">{children}</main>
      </div>
    </div>
  );
}
