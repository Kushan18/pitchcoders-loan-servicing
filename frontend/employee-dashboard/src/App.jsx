import React, { useState } from "react";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { EmployeeLoginView } from "./components/EmployeeLoginView";
import { useEmployeeQueue } from "./hooks/useEmployeeQueue";
import { DashboardLayout } from "./layouts/DashboardLayout";
import { QueueOverviewPage } from "./pages/QueueOverviewPage";
import { InvestigationDetailPage } from "./pages/InvestigationDetailPage";

function EmployeeWorkbenchShell() {
  const { session, loginWithToken, logout } = useAuth();
  const [authBanner, setAuthBanner] = useState("");
  const [activePage, setActivePage] = useState("queue");
  const [selectedRequestId, setSelectedRequestId] = useState("");

  const handleUnauthorized = (msg) => {
    setAuthBanner(msg || "Your employee token is invalid or expired. Please sign in again.");
    logout();
  };

  const { queue, allRequests, health, loading, error, refresh } = useEmployeeQueue(
    session,
    handleUnauthorized
  );

  if (!session) {
    return (
      <EmployeeLoginView
        initialError={authBanner}
        onLogin={(tok) => {
          setAuthBanner("");
          loginWithToken(tok);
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
      activePage={activePage === "detail" ? "queue" : activePage}
      onNavigate={setActivePage}
      session={session}
      queueCount={queue.length}
      totalCount={allRequests.length}
      health={health}
      onRefresh={refresh}
      loading={loading}
      onLogout={logout}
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
    <AuthProvider>
      <EmployeeWorkbenchShell />
    </AuthProvider>
  );
}
