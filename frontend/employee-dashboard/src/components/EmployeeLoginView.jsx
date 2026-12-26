import React, { useState } from "react";
import { employeeApi } from "../services/apiClient";
import {
  EMPLOYEE_DEMO_ACCOUNTS,
  GENERIC_LOGIN_ERROR,
  getLoginErrorMessage,
} from "../utils/loginHelpers";
import { ApprovalTimeline } from "./ApprovalTimeline";
import "../styles/employeeLogin.css";

/**
 * Employee Servicing Workbench sign-in screen.
 * Exclusively for Loan Servicing Agents and Relationship Managers — contains no customer login
 * tabs, customer accounts, or mock authentication. Uses the real backend auth endpoints.
 */
export function EmployeeLoginView({ onLogin, onPasswordLogin, initialError = "" }) {
  const [mode, setMode] = useState("password");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(initialError);
  const [shakeKey, setShakeKey] = useState(0);

  const [tokenInput, setTokenInput] = useState("");
  const [roleHint, setRoleHint] = useState("loan_servicing_agent");

  // Direct import.meta.env checks allow Vite to statically tree-shake both blocks out of prod builds.
  const showDemoHelper = import.meta.env.VITE_DEMO_MODE === "true";
  const showDevToken = import.meta.env.DEV && import.meta.env.VITE_ENABLE_DEV_TOKEN === "true";

  const cliCommand =
    roleHint === "loan_servicing_agent"
      ? ".\\.venv\\Scripts\\python.exe -m backend.app.core.auth --role loan_servicing_agent --actor-id lsa-employee-1"
      : ".\\.venv\\Scripts\\python.exe -m backend.app.core.auth --role relationship_manager --actor-id rm-manager-1";

  const triggerError = (msg) => {
    setError(msg);
    setShakeKey((k) => k + 1);
  };

  const handlePasswordSubmit = async (e) => {
    e.preventDefault();
    const cleanUser = username.trim();
    if (!cleanUser || !password) {
      triggerError("Enter your username and password.");
      const targetId = cleanUser ? "employee-password" : "employee-username";
      document.getElementById(targetId)?.focus();
      return;
    }
    setError("");
    setSubmitting(true);
    try {
      const resp = await employeeApi.login(cleanUser, password);
      const role = resp?.user?.role;
      if (role !== "loan_servicing_agent" && role !== "relationship_manager") {
        // Silently revoke non-employee session and return generic error to prevent role enumeration
        if (resp?.access_token) {
          employeeApi.logout(resp.access_token, resp.refresh_token || null).catch(() => {});
        }
        triggerError(GENERIC_LOGIN_ERROR);
        return;
      }
      if (typeof onPasswordLogin === "function") {
        onPasswordLogin(resp);
      } else {
        onLogin(resp.access_token);
      }
    } catch (err) {
      triggerError(getLoginErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  const handleTokenSubmit = (e) => {
    e.preventDefault();
    setError("");
    try {
      onLogin(tokenInput);
    } catch (err) {
      triggerError(err.message || GENERIC_LOGIN_ERROR);
    }
  };

  return (
    <div className="emp-login-shell">
      <section className="emp-login-story" aria-label="How a request is approved">
        <div className="emp-login-brand">
          <span className="emp-login-mark" aria-hidden="true">
            P
          </span>
          PitchCoders Servicing Workbench
        </div>

        <div>
          <h1>Every request gets two sets of human eyes.</h1>
          <p className="emp-login-lede">
            The system gathers the evidence. A Loan Servicing Agent reviews it first. Only then can
            a Relationship Manager decide.
          </p>
        </div>

        <ApprovalTimeline />
      </section>

      <main className="emp-login-panel">
        <div className="emp-login-card">
          <h2>Employee sign in</h2>
          <p className="emp-login-sub">Open your review queue and audit history.</p>

          <div className="emp-login-roles" aria-label="Authorized employee roles">
            <span>Loan Servicing Agent</span>
            <span>Relationship Manager</span>
          </div>

          {showDevToken && (
            <div className="emp-login-tabs" role="tablist" aria-label="Sign-in method">
              <button
                type="button"
                role="tab"
                aria-selected={mode === "password"}
                className={`emp-login-tab${mode === "password" ? " is-active" : ""}`}
                onClick={() => {
                  setMode("password");
                  setError("");
                }}
              >
                Employee Sign In
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={mode === "token"}
                className={`emp-login-tab${mode === "token" ? " is-active" : ""}`}
                onClick={() => {
                  setMode("token");
                  setError("");
                }}
              >
                Developer Token (dev only)
              </button>
            </div>
          )}

          {mode === "password" || !showDevToken ? (
            <>
              <form
                key={shakeKey > 0 ? `shake-${shakeKey}` : "idle"}
                className={shakeKey > 0 ? "emp-login-shake" : ""}
                onSubmit={handlePasswordSubmit}
                noValidate
              >
                <div className="emp-login-field">
                  <label htmlFor="employee-username">Username</label>
                  <input
                    id="employee-username"
                    name="username"
                    className="emp-login-input"
                    autoComplete="username"
                    autoCapitalize="none"
                    spellCheck={false}
                    value={username}
                    onChange={(e) => {
                      setUsername(e.target.value);
                      if (error) setError("");
                    }}
                    aria-invalid={error ? "true" : "false"}
                    required
                  />
                </div>

                <div className="emp-login-field">
                  <label htmlFor="employee-password">Password</label>
                  <div className="emp-login-inwrap">
                    <input
                      id="employee-password"
                      name="password"
                      type={showPassword ? "text" : "password"}
                      className="emp-login-input"
                      style={{ paddingRight: 64 }}
                      autoComplete="current-password"
                      value={password}
                      onChange={(e) => {
                        setPassword(e.target.value);
                        if (error) setError("");
                      }}
                      aria-invalid={error ? "true" : "false"}
                      required
                    />
                    <button
                      type="button"
                      className="emp-login-toggle"
                      aria-controls="employee-password"
                      aria-pressed={showPassword}
                      onClick={() => setShowPassword((prev) => !prev)}
                    >
                      {showPassword ? "Hide" : "Show"}
                    </button>
                  </div>
                </div>

                {error && (
                  <p className="emp-login-error" role="alert">
                    {error}
                  </p>
                )}

                <button type="submit" className="emp-login-go" disabled={submitting}>
                  {submitting && <span className="emp-login-spin" aria-hidden="true" />}
                  <span>{submitting ? "Signing in" : "Sign in to workbench"}</span>
                </button>
              </form>

              <p className="emp-login-foot">
                Access is checked on the server, and every action you take is recorded in the audit
                trail.
              </p>

              {showDemoHelper && (
                <details className="emp-login-demo">
                  <summary>Demo Accounts</summary>
                  <p>
                    Evaluation mode only. Clicking <strong>Use</strong> fills the username field —
                    enter the password from <code>DEMO_LOGIN_GUIDE.md</code>.
                  </p>
                  <table>
                    <thead>
                      <tr>
                        <th scope="col">Username</th>
                        <th scope="col">Role</th>
                        <th scope="col" aria-label="Action" />
                      </tr>
                    </thead>
                    <tbody>
                      {EMPLOYEE_DEMO_ACCOUNTS.map((acc) => (
                        <tr key={acc.username}>
                          <td>
                            <code>{acc.username}</code>
                          </td>
                          <td>{acc.roleLabel}</td>
                          <td style={{ textAlign: "right" }}>
                            <button
                              type="button"
                              onClick={() => {
                                setUsername(acc.username);
                                setPassword("");
                                setError("");
                                document.getElementById("employee-password")?.focus();
                              }}
                            >
                              Use
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </details>
              )}
            </>
          ) : (
            <div>
              {error && (
                <p className="emp-login-error" role="alert">
                  {error}
                </p>
              )}
              <div className="emp-login-dev-box">
                <div className="emp-login-dev-head">
                  <span>Generate Employee Token (Local CLI)</span>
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
                <div className="emp-login-code">{cliCommand}</div>
              </div>
              <form onSubmit={handleTokenSubmit}>
                <div className="emp-login-field">
                  <label htmlFor="employee-bearer-token">Signed Employee Bearer Token</label>
                  <textarea
                    id="employee-bearer-token"
                    rows={3}
                    className="emp-login-input"
                    placeholder="Paste signed JWT token (<header>.<payload>.<signature>)"
                    value={tokenInput}
                    onChange={(e) => setTokenInput(e.target.value)}
                    required
                  />
                </div>
                <button type="submit" className="emp-login-go">
                  Sign in with Bearer token
                </button>
              </form>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}
