import React, { useCallback, useEffect, useState } from "react";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { ThemeProvider } from "./context/ThemeContext";
import { TokenLoginView } from "./components/TokenLoginView";
import { useCustomerData } from "./hooks/useCustomerData";
import { PortalLayout } from "./layouts/PortalLayout";
import { DashboardOverviewPage } from "./pages/DashboardOverviewPage";
import { LoansAndPaymentsPage } from "./pages/LoansAndPaymentsPage";
import { NewRequestPage } from "./pages/NewRequestPage";
import { RequestsListPage } from "./pages/RequestsListPage";
import { RequestDetailPage } from "./pages/RequestDetailPage";
import { NotificationsPage } from "./pages/NotificationsPage";
import { ProfilePage } from "./pages/ProfilePage";

const PAGE_TITLES = {
  overview: ["Customer Dashboard", "Loan summaries, payment status, and servicing workflows"],
  loans: ["Loans & Payments", "Account terms, EMI calculations, payment history, and documents"],
  "new-request": ["Submit Servicing Request", "Choose one of the five official workflows"],
  requests: ["My Requests", "Track live workflow states and employee review progress"],
  "request-detail": ["Request Details", "Investigation findings, policy evidence, and clarifications"],
  notifications: ["Notifications", "Persisted workflow notifications for your account"],
  profile: ["Customer Profile", "Verified synthetic customer metadata"],
};

function CustomerPortalShell() {
  const { session, loginWithToken, loginWithSession, logout } = useAuth();
  const [authBanner, setAuthBanner] = useState("");
  const [activePage, setActivePage] = useState("overview");
  const [selectedRequestType, setSelectedRequestType] = useState("loan_modification");
  const [selectedRequestId, setSelectedRequestId] = useState("");

  const resetPortalNavigation = useCallback(() => {
    setActivePage("overview");
    setSelectedRequestId("");
    setSelectedRequestType("loan_modification");
  }, []);

  const handleUnauthorized = useCallback(
    (msg) => {
      resetPortalNavigation();
      setAuthBanner(msg || "Your session token is invalid or expired. Please sign in again.");
      logout();
    },
    [logout, resetPortalNavigation]
  );

  const { overview, loading, error, refresh, clearCustomerData } = useCustomerData(
    session,
    handleUnauthorized
  );

  const handleLogout = useCallback(() => {
    clearCustomerData();
    resetPortalNavigation();
    setAuthBanner("");
    logout();
  }, [clearCustomerData, logout, resetPortalNavigation]);

  useEffect(() => {
    resetPortalNavigation();
  }, [session?.customerId, resetPortalNavigation]);

  const scrollToTop = useCallback(() => {
    if (typeof window !== "undefined" && typeof window.scrollTo === "function") {
      window.scrollTo({ top: 0, left: 0, behavior: "auto" });
    }
  }, []);

  const navigateTo = useCallback(
    (pageId) => {
      setActivePage(pageId);
      scrollToTop();
    },
    [scrollToTop]
  );

  useEffect(() => {
    scrollToTop();
  }, [activePage, scrollToTop]);

  if (!session) {
    return (
      <TokenLoginView
        initialError={authBanner}
        onLogin={(tok) => {
          setAuthBanner("");
          resetPortalNavigation();
          loginWithToken(tok);
        }}
        onPasswordLogin={(resp) => {
          setAuthBanner("");
          resetPortalNavigation();
          loginWithSession(resp);
        }}
      />
    );
  }

  const openNewRequest = (requestType) => {
    setSelectedRequestType(requestType);
    setActivePage("new-request");
  };

  const openRequestDetail = (requestId) => {
    setSelectedRequestId(requestId);
    setActivePage("request-detail");
  };

  const [title, subtitle] = PAGE_TITLES[activePage] || PAGE_TITLES.overview;

  return (
    <PortalLayout
      key={session.customerId}
      activePage={activePage === "request-detail" ? "requests" : activePage}
      onNavigate={navigateTo}
      customer={overview?.customer}
      session={session}
      notificationCount={(overview?.notifications || []).length}
      requestCount={(overview?.requests || []).length}
      onRefresh={refresh}
      loading={loading}
      onLogout={handleLogout}
      title={title}
      subtitle={subtitle}
    >
      {error && (
        <div className="alert alert-danger" style={{ marginBottom: 16 }}>
          {error}
        </div>
      )}

      {!overview && loading ? (
        <div className="card">Loading customer dashboard from FastAPI backend...</div>
      ) : (
        <>
          {activePage === "overview" && (
            <DashboardOverviewPage
              overview={overview}
              onSelectRequestType={openNewRequest}
              onOpenRequest={openRequestDetail}
              onNavigate={navigateTo}
            />
          )}
          {activePage === "loans" && <LoansAndPaymentsPage overview={overview} />}
          {activePage === "new-request" && (
            <NewRequestPage
              session={session}
              overview={overview}
              initialRequestType={selectedRequestType}
              onSubmitted={refresh}
              onOpenRequest={openRequestDetail}
            />
          )}
          {activePage === "requests" && (
            <RequestsListPage
              overview={overview}
              onOpenRequest={openRequestDetail}
              onNavigateNew={() => setActivePage("new-request")}
            />
          )}
          {activePage === "request-detail" && (
            <RequestDetailPage
              session={session}
              requestId={selectedRequestId}
              onBack={() => setActivePage("requests")}
              onUpdated={refresh}
              onUnauthorized={handleUnauthorized}
            />
          )}
          {activePage === "notifications" && (
            <NotificationsPage overview={overview} onOpenRequest={openRequestDetail} />
          )}
          {activePage === "profile" && <ProfilePage overview={overview} session={session} />}
        </>
      )}
    </PortalLayout>
  );
}

export default function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <CustomerPortalShell />
      </AuthProvider>
    </ThemeProvider>
  );
}
