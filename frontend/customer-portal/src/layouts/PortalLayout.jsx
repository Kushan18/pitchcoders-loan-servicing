import React from "react";

const NAV_ITEMS = [
  { id: "overview", label: "Overview" },
  { id: "loans", label: "Loans & Payments" },
  { id: "new-request", label: "New Request" },
  { id: "requests", label: "My Requests" },
  { id: "notifications", label: "Notifications" },
  { id: "profile", label: "Profile" },
];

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
      <aside className="sidebar">
        <div>
          <div className="brand">
            <div className="brand-mark">P</div>
            <div>
              <div className="brand-title">PitchCoders</div>
              <div className="brand-sub">Customer Servicing Portal</div>
            </div>
          </div>

          <nav className="nav-list" aria-label="Customer Portal navigation">
            {NAV_ITEMS.map((item) => {
              const count =
                item.id === "notifications"
                  ? notificationCount
                  : item.id === "requests"
                    ? requestCount
                    : 0;
              return (
                <button
                  key={item.id}
                  type="button"
                  className={`nav-item ${activePage === item.id ? "active" : ""}`}
                  onClick={() => onNavigate(item.id)}
                >
                  <span className="nav-item-left">{item.label}</span>
                  {count > 0 && <span className="nav-pill">{count}</span>}
                </button>
              );
            })}
          </nav>
        </div>

        <div className="sidebar-footer">
          <div className="user-chip">
            <div className="user-chip-name">{customer?.full_name || session?.customerId}</div>
            <div className="user-chip-meta">
              {session?.customerId} · Role: {session?.role}
            </div>
          </div>
          <button type="button" className="btn btn-ghost" onClick={onLogout}>
            Sign Out
          </button>
        </div>
      </aside>

      <div className="main-col">
        <header className="topbar">
          <div>
            <h1>{title}</h1>
            {subtitle && <p className="topbar-sub">{subtitle}</p>}
          </div>
          <div className="topbar-actions">
            <button
              type="button"
              className="btn btn-secondary"
              onClick={onRefresh}
              disabled={loading}
            >
              {loading ? "Syncing..." : "Refresh Data"}
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => onNavigate("new-request")}
            >
              + New Request
            </button>
          </div>
        </header>

        <main className="content-area">{children}</main>
      </div>
    </div>
  );
}
