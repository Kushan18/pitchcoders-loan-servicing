import React, { useCallback, useEffect, useState } from "react";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { ThemeProvider } from "./context/ThemeContext";
import { EmployeeLoginView } from "./components/EmployeeLoginView";
import { useEmployeeQueue } from "./hooks/useEmployeeQueue";
import { DashboardLayout } from "./layouts/DashboardLayout";
import { QueueOverviewPage } from "./pages/QueueOverviewPage";
import { InvestigationDetailPage } from "./pages/InvestigationDetailPage";

function EmployeeWorkbenchShell() {
  const { session, loginWithToken, loginWithSession, logout } = useAuth();
  const [authBanner, setAuthBanner] = useState("");
  const [activePage, setActivePage] = useState("queue");
  const [selectedRequestId, setSelectedRequestId] = useState("");

  const resetNavigation = useCallback(() => {
    setActivePage("queue");
    setSelectedRequestId("");
  }, []);

  const handleUnauthorized = useCallback(
    (msg) => {
      resetNavigation();
      setAuthBanner(msg || "Your employee token is invalid or expired. Please sign in again.");
      logout();
    },
    [logout, resetNavigation]
  );

  const { queue, allRequests, health, loading, error, refresh, clearQueueData } = useEmployeeQueue(
    session,
    handleUnauthorized
  );

  const handleLogout = useCallback(() => {
    clearQueueData();
    resetNavigation();
    setAuthBanner("");
    logout();
  }, [clearQueueData, logout, resetNavigation]);

  useEffect(() => {
    resetNavigation();
  }, [session?.actorId, session?.role, resetNavigation]);

  if (!session) {
    return (
      <EmployeeLoginView
        initialError={authBanner}
        onLogin={(tok) => {
          setAuthBanner("");
          resetNavigation();
          loginWithToken(tok);
        }}
        onPasswordLogin={(resp) => {
          setAuthBanner("");
          resetNavigation();
          loginWithSession(resp);
        }}
      />
    );
  }

  const openDetail = (reqId) => {
    setSelectedRequestId(reqId);
    setActivePage("detail");
  };

  const title =
    activePage === "detail"
      ? "Request Investigation & Decision"
      : activePage === "all"
        ? "All Servicing Requests"
        : "Employee Review Queue";
  const subtitle =
    activePage === "detail"
      ? "Inspect verified customer data, policy citations, calculations, and audit trail"
      : "AI investigates and recommends — authorized employees retain final decision authority";

  return (
    <DashboardLayout
      key={`${session.role}:${session.actorId}`}
      activePage={activePage === "detail" ? "queue" : activePage}
      onNavigate={setActivePage}
      session={session}
      queueCount={queue.length}
      totalCount={allRequests.length}
      health={health}
      onRefresh={() => refresh()}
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

      {activePage === "detail" ? (
        <InvestigationDetailPage
          session={session}
          requestId={selectedRequestId}
          onBack={() => setActivePage("queue")}
          onActionCompleted={refresh}
          onUnauthorized={handleUnauthorized}
        />
      ) : (
        <QueueOverviewPage
          requests={queue}
          allRequests={allRequests}
          mode={activePage === "all" ? "all" : "queue"}
          session={session}
          onOpenRequest={openDetail}
        />
      )}
    </DashboardLayout>
  );
}

export default function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <EmployeeWorkbenchShell />
      </AuthProvider>
    </ThemeProvider>
  );
}
