import React, { useState } from "react";

export function EmployeeLoginView({ onLogin, initialError = "" }) {
  const [tokenInput, setTokenInput] = useState("");
  const [roleHint, setRoleHint] = useState("loan_servicing_agent");
  const [error, setError] = useState(initialError);

  const cliCommand =
    roleHint === "loan_servicing_agent"
      ? ".\\.venv\\Scripts\\python.exe -m backend.app.core.auth --role loan_servicing_agent --actor-id lsa-employee-1"
      : ".\\.venv\\Scripts\\python.exe -m backend.app.core.auth --role relationship_manager --actor-id rm-manager-1";

  const handleSubmit = (e) => {
    e.preventDefault();
    setError("");
    try {
      onLogin(tokenInput);
    } catch (err) {
      setError(err.message || "Authentication failed.");
    }
  };

  return (
    <div className="login-shell">
      <div className="login-card stack-lg">
        <div>
          <div style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 10 }}>
            <div className="brand-mark">P</div>
            <div>
              <div style={{ fontSize: 18, fontWeight: 700, color: "var(--navy-900)" }}>
                PitchCoders Servicing Workbench
              </div>
              <div style={{ fontSize: 12.5, color: "var(--slate-500)" }}>
                Employee Investigation & Human-in-the-Loop Approval Dashboard
              </div>
            </div>
          </div>
          <p style={{ margin: 0, color: "var(--slate-600)", fontSize: 13.5 }}>
            Sign in with a signed <code>loan_servicing_agent</code> or <code>relationship_manager</code>{" "}
            Bearer token. Server-side RBAC enforces mandatory LSA review prior to any RM decision.
          </p>
        </div>

        <div className="card" style={{ background: "var(--surface-bg)", padding: 14 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, marginBottom: 8 }}>
            <span style={{ fontSize: 12, fontWeight: 650, color: "var(--navy-800)" }}>
              Generate Employee Token (Local CLI)
            </span>
            <select
              aria-label="Employee role for CLI command"
              className="select"
              style={{ width: "auto", padding: "4px 8px", fontSize: 12 }}
              value={roleHint}
              onChange={(e) => setRoleHint(e.target.value)}
            >
              <option value="loan_servicing_agent">Loan Servicing Agent (LSA)</option>
              <option value="relationship_manager">Relationship Manager (RM)</option>
            </select>
          </div>
          <div className="code-box">{cliCommand}</div>
        </div>

        {error && (
          <div className="alert alert-danger" role="alert">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="stack-md">
          <div className="field">
            <label htmlFor="employee-bearer-token">Signed Employee Bearer Token</label>
            <textarea
              id="employee-bearer-token"
              rows={3}
              className="textarea"
              placeholder="Paste signed JWT token (<header>.<payload>.<signature>)"
              value={tokenInput}
              onChange={(e) => setTokenInput(e.target.value)}
              required
            />
          </div>
          <button type="submit" className="btn btn-primary">
            Sign In to Employee Dashboard
          </button>
        </form>
      </div>
    </div>
  );
}
