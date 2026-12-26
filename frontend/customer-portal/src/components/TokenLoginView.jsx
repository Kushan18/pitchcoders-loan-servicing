import React, { useState } from "react";
import { customerApi } from "../services/apiClient";
import {
  CUSTOMER_DEMO_ACCOUNTS,
  GENERIC_LOGIN_ERROR,
  getLoginErrorMessage,
} from "../utils/loginHelpers";
import { LoanBalanceChart } from "./LoanBalanceChart";
import "../styles/customerLogin.css";

/**
 * Customer Self-Service Portal sign-in screen.
 * Exclusively for loan customers — contains no employee login tabs, roles, or credentials.
 */
export function TokenLoginView({ onLogin, onPasswordLogin, initialError = "" }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(initialError);
  const [shakeKey, setShakeKey] = useState(0);

  const [tokenInput, setTokenInput] = useState("");
  // Use direct import.meta.env expressions so Vite statically tree-shakes both blocks out of prod builds.
  const showDemoHelper = import.meta.env.VITE_DEMO_MODE === "true";
  const showDevToken = import.meta.env.DEV && import.meta.env.VITE_ENABLE_DEV_TOKEN === "true";

  const triggerError = (msg) => {
    setError(msg);
    setShakeKey((k) => k + 1);
  };

  const handlePasswordSubmit = async (e) => {
    e.preventDefault();
    const cleanUser = username.trim();
    if (!cleanUser || !password) {
      triggerError("Enter your username and password.");
      return;
    }
    setError("");
    setSubmitting(true);
    try {
      const resp = await customerApi.login(cleanUser, password);
      if (resp?.user?.role !== "customer") {
        // Avoid revealing account role details on the customer portal
        if (resp?.access_token) {
          customerApi.logout(resp.access_token, resp.refresh_token || null).catch(() => {});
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
    <div className="cp-login-shell">
      <section className="cp-login-story" aria-label="About the customer portal">
        <div className="cp-login-brand">
          <span className="cp-login-mark" aria-hidden="true">
            <svg viewBox="0 0 16 16" fill="none" stroke="#06242a" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M2 3c4 0 3 10 12 10" />
            </svg>
          </span>
          PitchCoders Loan Servicing
        </div>

        <div>
          <h1>Your loan, in plain numbers.</h1>
          <p>
            Ask for a payment change, a deferral or a new due date, and follow your request until
            an authorized person signs it off.
          </p>
        </div>

        <LoanBalanceChart />
      </section>

      <main className="cp-login-panel">
        <div className="cp-login-card">
          <h2>Welcome back</h2>
          <p className="cp-login-sub">Sign in to see your loans and requests.</p>

          <form
            key={shakeKey > 0 ? `shake-${shakeKey}` : "idle"}
            className={shakeKey > 0 ? "cp-login-shake" : ""}
            onSubmit={handlePasswordSubmit}
            noValidate
          >
            <div className="cp-login-field">
              <label htmlFor="customer-username">Username</label>
              <input
                id="customer-username"
                name="username"
                className="cp-login-input"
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
              <p className="cp-login-hint">Use the username from your welcome letter.</p>
            </div>

            <div className="cp-login-field">
              <label htmlFor="customer-password">Password</label>
              <div className="cp-login-inwrap">
                <input
                  id="customer-password"
                  name="password"
                  type={showPassword ? "text" : "password"}
                  className="cp-login-input"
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
                  className="cp-login-toggle"
                  aria-controls="customer-password"
                  aria-pressed={showPassword}
                  onClick={() => setShowPassword((prev) => !prev)}
                >
                  {showPassword ? "Hide" : "Show"}
                </button>
              </div>
            </div>

            {error && (
              <p className="cp-login-error" role="alert">
                {error}
              </p>
            )}

            <button type="submit" className="cp-login-go" disabled={submitting}>
              {submitting && <span className="cp-login-spin" aria-hidden="true" />}
              <span>{submitting ? "Signing in" : "Sign in"}</span>
            </button>
          </form>

          <p className="cp-login-foot">
            Need access? Contact your branch. Accounts are created for existing loan customers only.
          </p>

          {showDemoHelper && (
            <details className="cp-login-demo">
              <summary>Demo Accounts</summary>
              <p>
                Evaluation mode only. Clicking <strong>Use</strong> fills the username field — enter
                the password from <code>DEMO_LOGIN_GUIDE.md</code>.
              </p>
              <table>
                <thead>
                  <tr>
                    <th scope="col" style={{ textAlign: "left", paddingBottom: 6, color: "var(--cp-muted)", fontWeight: 600 }}>Username</th>
                    <th scope="col" style={{ textAlign: "left", paddingBottom: 6, color: "var(--cp-muted)", fontWeight: 600 }}>Account type</th>
                    <th scope="col" aria-label="Action" />
                  </tr>
                </thead>
                <tbody>
                  {CUSTOMER_DEMO_ACCOUNTS.map((acc) => (
                    <tr key={acc.username}>
                      <td><code>{acc.username}</code></td>
                      <td>{acc.label}</td>
                      <td style={{ textAlign: "right" }}>
                        <button
                          type="button"
                          onClick={() => {
                            setUsername(acc.username);
                            setPassword("");
                            setError("");
                            document.getElementById("customer-password")?.focus();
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

          {showDevToken && (
            <details className="cp-login-dev">
              <summary>Developer Bearer Token (dev only)</summary>
              <form onSubmit={handleTokenSubmit} style={{ paddingBottom: 12 }}>
                <div className="cp-login-field">
                  <label htmlFor="customer-bearer-token">Signed Customer JWT</label>
                  <textarea
                    id="customer-bearer-token"
                    rows={3}
                    className="cp-login-input"
                    placeholder="Paste signed JWT token"
                    value={tokenInput}
                    onChange={(e) => setTokenInput(e.target.value)}
                    required
                  />
                </div>
                <button type="submit" className="cp-login-go">
                  Sign in with Bearer token
                </button>
              </form>
            </details>
          )}
        </div>
      </main>
    </div>
  );
}
