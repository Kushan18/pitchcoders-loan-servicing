import React, { useEffect, useId, useRef, useState } from "react";
import { useTheme } from "../context/ThemeContext";
import { getThemeToggleLabel } from "../utils/themeHelpers";
import {
  TOP_NAV_TABS,
  getCustomerInitials,
  resolveActiveNavKey,
  shouldShowBadge,
} from "../utils/topNavHelpers";
import "../styles/topNav.css";

/**
 * Customer Portal horizontal top navigation bar.
 * Replaces the previous left sidebar while preserving existing state-based navigation,
 * authenticated customer session data, request/notification counts, and logout behavior.
 */
export function TopNav({
  activePage,
  onNavigate,
  customer,
  session,
  requestCount,
  notificationCount,
  onLogout,
}) {
  const [menuOpen, setMenuOpen] = useState(false);
  const avatarBtnRef = useRef(null);
  const menuRef = useRef(null);
  const menuId = useId();
  const { effectiveTheme, toggleTheme } = useTheme();
  const isDark = effectiveTheme === "dark";
  const themeToggleLabel = getThemeToggleLabel(effectiveTheme);

  const currentNavKey = resolveActiveNavKey(activePage);
  const customerName = customer?.full_name || session?.displayName || session?.customerId || "Customer";
  const customerId = session?.customerId || customer?.customer_id || "";
  const initials = getCustomerInitials(customer?.full_name || session?.displayName, customerId);
  const showReqBadge = shouldShowBadge(requestCount);
  const showNotifBadge = shouldShowBadge(notificationCount);

  useEffect(() => {
    if (!menuOpen) return undefined;

    const handlePointerDown = (e) => {
      if (
        menuRef.current &&
        !menuRef.current.contains(e.target) &&
        avatarBtnRef.current &&
        !avatarBtnRef.current.contains(e.target)
      ) {
        setMenuOpen(false);
      }
    };

    const handleKeyDown = (e) => {
      if (e.key === "Escape") {
        setMenuOpen(false);
        avatarBtnRef.current?.focus();
      }
    };

    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [menuOpen]);

  const navigateAndClose = (pageId) => {
    setMenuOpen(false);
    if (typeof onNavigate === "function") {
      onNavigate(pageId);
    }
  };

  return (
    <header className="cp-topbar">
      <button
        type="button"
        className="cp-topbar-brand"
        onClick={() => navigateAndClose("overview")}
        aria-label="PitchCoders Loan Servicing — go to overview"
      >
        <span className="cp-topbar-mark" aria-hidden="true">
          P
        </span>
        <div>
          PitchCoders
          <small>Loan servicing</small>
        </div>
      </button>

      <nav className="cp-topbar-tabs" aria-label="Main">
        {TOP_NAV_TABS.map((tab) => {
          const isCurrent = currentNavKey === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              className="cp-topbar-tab"
              aria-current={isCurrent ? "page" : undefined}
              onClick={() => navigateAndClose(tab.id)}
            >
              <span>{tab.label}</span>
              {tab.id === "requests" && showReqBadge && (
                <span className="cp-topbar-count">{requestCount}</span>
              )}
            </button>
          );
        })}
      </nav>

      <div className="cp-topbar-tools">
        <button
          type="button"
          className="cp-topbar-cta"
          aria-current={currentNavKey === "new-request" ? "page" : undefined}
          onClick={() => navigateAndClose("new-request")}
        >
          + New request
        </button>

        <button
          type="button"
          className={`cp-topbar-iconbtn cp-theme-btn${isDark ? " is-dark" : ""}`}
          aria-label={themeToggleLabel}
          title={themeToggleLabel}
          onClick={toggleTheme}
        >
          <span className="cp-theme-icons" aria-hidden="true">
            <svg
              className="cp-theme-icon cp-theme-moon"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.8"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
            </svg>
            <svg
              className="cp-theme-icon cp-theme-sun"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.8"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <circle cx="12" cy="12" r="4" />
              <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41" />
            </svg>
          </span>
        </button>

        <button
          type="button"
          className="cp-topbar-iconbtn"
          aria-current={currentNavKey === "notifications" ? "page" : undefined}
          aria-label={showNotifBadge ? `Notifications (${notificationCount})` : "Notifications"}
          onClick={() => navigateAndClose("notifications")}
        >
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <path d="M6 17v-6a6 6 0 0112 0v6l1.5 2h-15z" />
            <path d="M10 21a2 2 0 004 0" />
          </svg>
          {showNotifBadge && <span className="cp-topbar-count">{notificationCount}</span>}
        </button>

        <button
          ref={avatarBtnRef}
          type="button"
          className="cp-topbar-userbtn"
          aria-expanded={menuOpen}
          aria-controls={menuId}
          aria-label="Account menu"
          onClick={() => setMenuOpen((prev) => !prev)}
        >
          <span className="cp-topbar-ava" aria-hidden="true">
            {initials}
          </span>
        </button>
      </div>

      {menuOpen && (
        <div ref={menuRef} id={menuId} className="cp-umenu" role="menu" aria-label="Account options">
          <div className="cp-umenu-head">
            <b>{customerName}</b>
            {customerId && <small>Customer ID {customerId}</small>}
          </div>
          <button
            type="button"
            role="menuitem"
            className="cp-umenu-item"
            aria-current={currentNavKey === "profile" ? "page" : undefined}
            onClick={() => navigateAndClose("profile")}
          >
            Profile
          </button>
          <button
            type="button"
            role="menuitem"
            className="cp-umenu-item"
            onClick={() => {
              setMenuOpen(false);
              if (typeof onLogout === "function") onLogout();
            }}
          >
            Sign out
          </button>
        </div>
      )}
    </header>
  );
}
