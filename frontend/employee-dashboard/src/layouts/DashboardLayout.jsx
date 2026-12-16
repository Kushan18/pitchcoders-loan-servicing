import React from "react";

const NAV_ITEMS = [
  { id: "queue", label: "Review Queue" },
  { id: "all", label: "All Requests" },
];

export function DashboardLayout({
  activePage,
  onNavigate,
  session,
  queueCount,
  totalCount,
  health,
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
              <div className="brand-sub">Employee Servicing Workbench</div>
            </div>
          </div>

          <nav className="nav-list" aria-label="Employee Dashboard navigation">
            {NAV_ITEMS.map((item) => {
              const count = item.id === "queue" ? queueCount : totalCount;
              return (
                <button
                  key={item.id}
                  type="button"
                  className={`nav-item ${activePage === item.id ? "active" : ""}`}
                  onClick={() => onNavigate(item.id)}
                >
                  <span>{item.label}</span>
                  <span className="nav-pill">{count}</span>
                </button>
              );
            })}
          </nav>

          {health && (
            <div
              style={{
                marginTop: 22,
                padding: 12,
                borderRadius: 8,
                background: "rgba(255,255,255,0.04)",
                fontSize: 12,
                color: "#cbd5e1",
              }}
            >
              <div style={{ fontWeight: 650, color: "#fff", marginBottom: 4 }}>System Readiness</div>
              <div>SQLite: {health.sqlite_ready ? "Ready" : "Unavailable"}</div>
              <div>Policy RAG: {health.rag_ready ? `${health.rag_chunks} chunks` : "Unavailable"}</div>
              <div>CSV Store: {health.csv_ready ? "Validated" : "Unavailable"}</div>
            </div>
          )}
        </div>

        <div className="sidebar-footer">
          <div className="user-chip">
            <div className="user-chip-name">{session?.actorId}</div>
            <div className="user-chip-meta">
              Role: {session?.role === "loan_servicing_agent" ? "Loan Servicing Agent" : "Relationship Manager"}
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
            <button type="button" className="btn btn-secondary" onClick={onRefresh} disabled={loading}>
              {loading ? "Refreshing..." : "Refresh Queue"}
            </button>
          </div>
        </header>

        <main className="content-area">{children}</main>
      </div>
    </div>
  );
}
