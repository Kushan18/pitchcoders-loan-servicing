import React, { useEffect, useRef, useState } from "react";
import { useTheme } from "../context/ThemeContext";
import { getEmployeeThemeLabel } from "../utils/themeHelpers";

const MOBILE_BREAKPOINT = 780;

const NAV_ITEMS = [
  { id: "queue", label: "Review Queue" },
  { id: "all", label: "All Requests" },
];

function NavIcon({ id }) {
  if (id === "queue") {
    return (
      <svg
        className="nav-icon"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.9"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
      >
        <path d="M9 5H7a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-2" />
        <rect x="9" y="3" width="6" height="4" rx="1" />
        <path d="m9 14 2 2 4-4" />
      </svg>
    );
  }
  return (
    <svg
      className="nav-icon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.9"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M8 6h13M8 12h13M8 18h13" />
      <circle cx="4" cy="6" r="1" fill="currentColor" stroke="none" />
      <circle cx="4" cy="12" r="1" fill="currentColor" stroke="none" />
      <circle cx="4" cy="18" r="1" fill="currentColor" stroke="none" />
    </svg>
  );
}

function SidebarToggleIcon({ collapsed, isMobile }) {
  if (isMobile) {
    return (
      <svg
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
      >
        <path d="M4 6h16M4 12h16M4 18h16" />
      </svg>
    );
  }
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.9"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <rect x="3" y="4" width="18" height="16" rx="2" />
      <path d="M9 4v16" />
      {collapsed ? <path d="m13 9 3 3-3 3" /> : <path d="m16 9-3 3 3 3" />}
    </svg>
  );
}

function SignOutIcon() {
  return (
    <svg
      className="nav-icon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.9"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
      <path d="m16 17 5-5-5-5" />
      <path d="M21 12H9" />
    </svg>
  );
}

function getActorInitial(actorId, role) {
  const clean = String(actorId || "").trim();
  if (clean) return clean[0].toUpperCase();
  return role === "relationship_manager" ? "R" : "L";
}

function checkIsMobileViewport() {
  if (typeof window === "undefined") return false;
  return window.innerWidth <= MOBILE_BREAKPOINT;
}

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
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [isMobile, setIsMobile] = useState(() => checkIsMobileViewport());
  const toggleBtnRef = useRef(null);
  const { theme, toggleTheme } = useTheme();
  const isDark = theme === "dark";
  const themeLabel = getEmployeeThemeLabel(theme);

  useEffect(() => {
    if (typeof window === "undefined") return undefined;
    const handleResize = () => {
      const mobileNow = checkIsMobileViewport();
      setIsMobile(mobileNow);
      if (!mobileNow) {
        setMobileOpen(false);
      }
    };
    handleResize();
    window.addEventListener("resize", handleResize);
    return () => window.removeEventListener("resize", handleResize);
  }, []);

  useEffect(() => {
    if (!mobileOpen) return undefined;
    const handleKeyDown = (e) => {
      if (e.key === "Escape") {
        setMobileOpen(false);
        toggleBtnRef.current?.focus();
      }
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [mobileOpen]);

  const roleLabel =
    session?.role === "loan_servicing_agent" ? "Loan Servicing Agent" : "Relationship Manager";
  const isExpanded = isMobile ? mobileOpen : !sidebarCollapsed;
  const toggleLabel = isMobile
    ? mobileOpen
      ? "Close navigation menu"
      : "Open navigation menu"
    : sidebarCollapsed
      ? "Expand sidebar"
      : "Collapse sidebar";

  const handleToggle = () => {
    if (isMobile) {
      setMobileOpen((prev) => !prev);
    } else {
      setSidebarCollapsed((prev) => !prev);
    }
  };

  const handleNavClick = (pageId) => {
    onNavigate(pageId);
    if (isMobile) {
      setMobileOpen(false);
    }
  };

  const effectiveCollapsed = !isMobile && sidebarCollapsed;

  return (
    <div
      className={`app-shell${effectiveCollapsed ? " sidebar-collapsed" : ""}${mobileOpen ? " sidebar-mobile-open" : ""}`}
    >
      {isMobile && mobileOpen && (
        <div
          className="sidebar-backdrop"
          aria-hidden="true"
          onClick={() => {
            setMobileOpen(false);
            toggleBtnRef.current?.focus();
          }}
        />
      )}

      <aside
        id="employee-sidebar"
        className={`sidebar${effectiveCollapsed ? " is-collapsed" : ""}${mobileOpen ? " is-mobile-open" : ""}`}
        aria-label="Employee sidebar"
      >
        <div className="sidebar-top">
          <div className="brand">
            <div className="brand-main">
              <div className="brand-mark" title="PitchCoders Employee Servicing Workbench">
                P
              </div>
              <div className="brand-copy">
                <div className="brand-title">PitchCoders</div>
                <div className="brand-sub">Employee Servicing Workbench</div>
              </div>
            </div>
            {isMobile ? (
              <button
                type="button"
                className="sidebar-close-btn"
                aria-label="Close navigation menu"
                onClick={() => {
                  setMobileOpen(false);
                  toggleBtnRef.current?.focus();
                }}
              >
                <svg
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                >
                  <path d="M18 6 6 18M6 6l12 12" />
                </svg>
              </button>
            ) : (
              <button
                type="button"
                className={`sidebar-inner-toggle${effectiveCollapsed ? " is-collapsed" : ""}`}
                aria-label={toggleLabel}
                aria-expanded={isExpanded}
                aria-controls="employee-sidebar"
                title={toggleLabel}
                onClick={handleToggle}
              >
                <SidebarToggleIcon collapsed={effectiveCollapsed} isMobile={false} />
              </button>
            )}
          </div>

          <nav className="nav-list" aria-label="Employee Dashboard navigation">
            {NAV_ITEMS.map((item) => {
              const count = item.id === "queue" ? queueCount : totalCount;
              const isActive = activePage === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  className={`nav-item${isActive ? " active" : ""}`}
                  aria-current={isActive ? "page" : undefined}
                  aria-label={`${item.label} (${count})`}
                  title={effectiveCollapsed ? `${item.label} (${count})` : undefined}
                  onClick={() => handleNavClick(item.id)}
                >
                  <span className="nav-item-main">
                    <NavIcon id={item.id} />
                    <span className="nav-label">{item.label}</span>
                  </span>
                  <span className="nav-pill" aria-hidden="true">
                    {count}
                  </span>
                </button>
              );
            })}
          </nav>

          {health && (
            <div className="sidebar-readiness">
              <div className="sidebar-readiness-title">System Readiness</div>
              <div>SQLite: {health.sqlite_ready ? "Ready" : "Unavailable"}</div>
              <div>Policy RAG: {health.rag_ready ? `${health.rag_chunks} chunks` : "Unavailable"}</div>
              <div>CSV Store: {health.csv_ready ? "Validated" : "Unavailable"}</div>
            </div>
          )}
        </div>

        <div className="sidebar-footer">
          <div
            className="user-chip"
            title={effectiveCollapsed ? `${session?.actorId || "Employee"} — ${roleLabel}` : undefined}
          >
            <span className="user-avatar-dot" aria-hidden="true">
              {getActorInitial(session?.actorId, session?.role)}
            </span>
            <div className="user-chip-copy">
              <div className="user-chip-name">{session?.actorId}</div>
              <div className="user-chip-meta">Role: {roleLabel}</div>
            </div>
          </div>
          <button
            type="button"
            className="btn btn-ghost sidebar-signout"
            aria-label="Sign Out"
            title={effectiveCollapsed ? "Sign Out" : undefined}
            onClick={onLogout}
          >
            <SignOutIcon />
            <span className="sidebar-signout-label">Sign Out</span>
          </button>
        </div>
      </aside>

      <div className="main-col">
        <header className="topbar">
          <div className="topbar-left">
            {isMobile && (
              <button
                ref={toggleBtnRef}
                type="button"
                className="sidebar-toggle-btn"
                aria-label={toggleLabel}
                aria-expanded={isExpanded}
                aria-controls="employee-sidebar"
                title={toggleLabel}
                onClick={handleToggle}
              >
                <SidebarToggleIcon collapsed={false} isMobile />
              </button>
            )}
            <div className="topbar-title-wrap">
              <h1>{title}</h1>
              {subtitle && <p className="topbar-sub">{subtitle}</p>}
            </div>
          </div>
          <div className="topbar-actions">
            <button
              type="button"
              className={`emp-theme-btn${isDark ? " is-dark" : ""}`}
              aria-label={themeLabel}
              title={themeLabel}
              onClick={toggleTheme}
            >
              <span className="emp-theme-icons" aria-hidden="true">
                <svg
                  className="emp-theme-icon emp-theme-moon"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.9"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                >
                  <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
                </svg>
                <svg
                  className="emp-theme-icon emp-theme-sun"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.9"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                >
                  <circle cx="12" cy="12" r="4" />
                  <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41" />
                </svg>
              </span>
            </button>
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
