import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { parseEmployeeToken, isTokenExpired } from "../utils/tokenAuth.js";
import { REQUEST_TYPE_LABELS, formatINR, getCurrentStatusSummary, getStatusVariant, isFinalizedStatus } from "../utils/formatters.js";
import { ApiError, apiRequest } from "../services/apiClient.js";
import {
  EMPLOYEE_DEMO_ACCOUNTS,
  GENERIC_LOGIN_ERROR,
  getLoginErrorMessage,
  isDemoModeEnabled,
  isDevTokenEnabled,
} from "../utils/loginHelpers.js";
import {
  EMPLOYEE_THEME_STORAGE_KEY,
  applyEmployeeThemeAttribute,
  getEmployeeThemeLabel,
  getNextEmployeeTheme,
  persistEmployeeTheme,
  readStoredEmployeeTheme,
} from "../utils/themeHelpers.js";

function b64UrlJson(obj) {
  return Buffer.from(JSON.stringify(obj))
    .toString("base64")
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
}

function makeJwtFixture(payloadObj, headerObj = { alg: "HS256", typ: "JWT" }) {
  return `${b64UrlJson(headerObj)}.${b64UrlJson(payloadObj)}.test_fixture_signature`;
}

test("parseEmployeeToken parses valid 3-part LSA and RM backend JWTs", () => {
  const now = Math.floor(Date.now() / 1000);
  const lsa = parseEmployeeToken(
    makeJwtFixture({
      customer_id: null,
      env: "development",
      exp: now + 3600,
      iat: now,
      role: "loan_servicing_agent",
      sub: "lsa-1",
    })
  );
  assert.equal(lsa.actorId, "lsa-1");
  assert.equal(lsa.role, "loan_servicing_agent");
  assert.equal(isTokenExpired(lsa), false);

  const rm = parseEmployeeToken(
    `Bearer ${makeJwtFixture({
      customer_id: null,
      env: "development",
      exp: now + 3600,
      iat: now,
      role: "relationship_manager",
      sub: "rm-1",
    })}`
  );
  assert.equal(rm.actorId, "rm-1");
  assert.equal(rm.role, "relationship_manager");
});

test("parseEmployeeToken rejects malformed, missing-claim, expired, and non-employee tokens", () => {
  const now = Math.floor(Date.now() / 1000);

  // Reject 2-part tokens
  assert.throws(
    () => parseEmployeeToken(`${b64UrlJson({ sub: "lsa-1", role: "loan_servicing_agent", exp: now + 600 })}.sig`),
    /Invalid token format/i
  );

  // Empty / malformed
  assert.throws(() => parseEmployeeToken(""), /enter a signed employee/i);
  assert.throws(() => parseEmployeeToken("bad-token"), /Invalid token format/i);

  // Missing sub / exp
  assert.throws(
    () => parseEmployeeToken(makeJwtFixture({ role: "loan_servicing_agent", exp: now + 600 })),
    /sub/i
  );
  assert.throws(
    () => parseEmployeeToken(makeJwtFixture({ sub: "rm-1", role: "relationship_manager" })),
    /exp/i
  );

  // Expired
  assert.throws(
    () => parseEmployeeToken(makeJwtFixture({ sub: "rm-1", role: "relationship_manager", exp: now - 5 })),
    /expired/i
  );

  // Customer or unknown role rejected in employee workbench
  assert.throws(
    () => parseEmployeeToken(makeJwtFixture({ sub: "cust-1", role: "customer", customer_id: "CUST-001", exp: now + 600 })),
    /employee role/i
  );
  assert.throws(
    () => parseEmployeeToken(makeJwtFixture({ sub: "x-1", role: "admin", exp: now + 600 })),
    /employee role/i
  );
});

test("employee formatters cover all five servicing request types", () => {
  assert.equal(Object.keys(REQUEST_TYPE_LABELS).length, 5);
  assert.match(formatINR(100000), /1,00,000/);
  assert.equal(getStatusVariant("pending_rm_decision"), "info");
  assert.equal(getStatusVariant("approved"), "success");
  assert.equal(getStatusVariant("rejected"), "danger");
});

test("apiRequest distinguishes caller abort from genuine timeout and preserves HTTP errors", async () => {
  const controller = new AbortController();
  controller.abort();
  await assert.rejects(
    () => apiRequest("/api/v1/health", { signal: controller.signal }),
    (err) => err.name === "AbortError" && !/timed out/i.test(err.message)
  );

  const originalFetch = globalThis.fetch;
  try {
    globalThis.fetch = (_url, { signal }) =>
      new Promise((_resolve, reject) => {
        signal.addEventListener("abort", () => {
          const abortErr = new Error("Aborted");
          abortErr.name = "AbortError";
          reject(abortErr);
        });
      });

    await assert.rejects(
      () => apiRequest("/api/v1/employee/queue", { timeoutMs: 15 }),
      (err) => err instanceof ApiError && err.status === 504 && /timed out/i.test(err.message)
    );

    globalThis.fetch = async () =>
      new Response(JSON.stringify({ detail: "Workflow persistence store is temporarily unavailable" }), {
        status: 503,
        headers: { "Content-Type": "application/json" },
      });

    await assert.rejects(
      () => apiRequest("/api/v1/employee/queue"),
      (err) => err instanceof ApiError && err.status === 503 && /temporarily unavailable/i.test(err.message)
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("useEmployeeQueue refresh callback stays independent of inline onUnauthorized callback", () => {
  const hookPath = path.resolve(import.meta.dirname, "../hooks/useEmployeeQueue.js");
  const hookSource = fs.readFileSync(hookPath, "utf8");
  assert.match(hookSource, /onUnauthorizedRef/);
  assert.doesNotMatch(hookSource, /useCallback\([\s\S]*?\[session\?\.token,\s*onUnauthorized\]/);
});

test("final decision status summary replaces stale pending recommendation wording and hides Investigate on completed rows", () => {
  assert.equal(isFinalizedStatus("approved"), true);
  assert.equal(isFinalizedStatus("rejected"), true);
  assert.equal(isFinalizedStatus("resolved"), true);
  assert.equal(isFinalizedStatus("awaiting_approval"), false);
  assert.equal(isFinalizedStatus("awaiting_info"), false);

  const approvedSummary = getCurrentStatusSummary({ status: "approved", lsa_review_completed: true });
  assert.equal(approvedSummary.variant, "success");
  assert.equal(approvedSummary.message, "RM approval recorded.");

  const rejectedSummary = getCurrentStatusSummary({ status: "rejected", lsa_review_completed: true });
  assert.equal(rejectedSummary.variant, "danger");
  assert.equal(rejectedSummary.message, "RM rejection recorded.");

  const resolvedSummary = getCurrentStatusSummary({ status: "resolved", lsa_review_completed: true });
  assert.equal(resolvedSummary.variant, "success");
  assert.equal(resolvedSummary.message, "Final servicing resolution recorded.");

  const pendingRmSummary = getCurrentStatusSummary({ status: "awaiting_approval", lsa_review_completed: true });
  assert.equal(pendingRmSummary.variant, "info");
  assert.match(pendingRmSummary.message, /Pending Relationship Manager final decision/i);

  const pendingLsaSummary = getCurrentStatusSummary({ status: "awaiting_approval", lsa_review_completed: false });
  assert.equal(pendingLsaSummary.variant, "info");
  assert.match(pendingLsaSummary.message, /Pending mandatory Loan Servicing Agent review/i);

  const queueSource = fs.readFileSync(
    path.resolve(import.meta.dirname, "../pages/QueueOverviewPage.jsx"),
    "utf8"
  );
  assert.match(queueSource, /isFinalizedStatus\(req\.status\)/);
  assert.match(queueSource, /View Record/);
  assert.match(queueSource, /Resolved/);
  assert.match(queueSource, /Final Decisions \(Approved \/ Rejected \/ Resolved\)/);

  const detailSource = fs.readFileSync(
    path.resolve(import.meta.dirname, "../pages/InvestigationDetailPage.jsx"),
    "utf8"
  );
  assert.match(detailSource, /Historical AI Investigation Recommendation/);
  assert.match(detailSource, /Read-Only Final Decision Recorded/);
  assert.match(detailSource, /alert-\$\{statusSummary\.variant\}/);
});

test("employee login stays strictly employee-only with safe demo/dev gating and generic errors", () => {
  assert.equal(getLoginErrorMessage({ status: 401, message: "Wrong password" }), GENERIC_LOGIN_ERROR);
  assert.match(getLoginErrorMessage({ status: 423, message: "Account temporarily locked" }), /locked/i);
  assert.match(getLoginErrorMessage({ status: 429, message: "Too many login attempts" }), /too many/i);

  assert.equal(isDemoModeEnabled({}), false);
  assert.equal(isDemoModeEnabled({ VITE_DEMO_MODE: "true" }), true);
  assert.equal(isDevTokenEnabled({ DEV: false, VITE_ENABLE_DEV_TOKEN: "true" }), false);
  assert.equal(isDevTokenEnabled({ DEV: true }), false);
  assert.equal(isDevTokenEnabled({ DEV: true, VITE_ENABLE_DEV_TOKEN: "true" }), true);

  assert.deepEqual(
    EMPLOYEE_DEMO_ACCOUNTS,
    [
      { username: "lsa01", roleLabel: "Loan Servicing Agent" },
      { username: "lsa02", roleLabel: "Loan Servicing Agent" },
      { username: "rm01", roleLabel: "Relationship Manager" },
      { username: "rm02", roleLabel: "Relationship Manager" },
    ]
  );

  const envDevLines = fs
    .readFileSync(path.resolve(import.meta.dirname, "../../.env.development"), "utf8")
    .split(/\r?\n/)
    .filter((line) => line.trim() && !line.trim().startsWith("#"))
    .join("\n");
  assert.match(envDevLines, /^VITE_DEMO_MODE=true$/m);
  assert.doesNotMatch(envDevLines, /PASSWORD|SECRET|TOKEN/i);

  const loginSource = fs.readFileSync(
    path.resolve(import.meta.dirname, "../components/EmployeeLoginView.jsx"),
    "utf8"
  );
  assert.match(loginSource, /Every request gets two sets of human eyes\./);
  assert.match(loginSource, /Employee sign in/);
  assert.match(loginSource, /Open your review queue and audit history\./);
  assert.match(loginSource, /Access is checked on the server, and every action you take is recorded in the audit/);
  assert.match(loginSource, /ApprovalTimeline/);
  assert.match(loginSource, /<summary>Demo Accounts<\/summary>/);
  assert.match(loginSource, /import\.meta\.env\.DEV && import\.meta\.env\.VITE_DEMO_MODE === "true"/);
  assert.match(loginSource, /setUsername\(acc\.username\);\s*setPassword\("DemoEmployee@2026"\);/);
  assert.doesNotMatch(loginSource, /fakeAuth|DemoCustomer@2026|cust001|cust002|cust028|LoanBalanceChart|Your loan, in plain numbers|fonts\.googleapis\.com/i);

  const timelineSource = fs.readFileSync(
    path.resolve(import.meta.dirname, "../components/ApprovalTimeline.jsx"),
    "utf8"
  );
  assert.match(timelineSource, /Customer request received/);
  assert.match(timelineSource, /System investigation/);
  assert.match(timelineSource, /Loan Servicing Agent review/);
  assert.match(timelineSource, /Relationship Manager decision/);
  assert.match(timelineSource, /prefers-reduced-motion: reduce/);
  assert.match(timelineSource, /Illustrative workflow guide only/);
});

test("DashboardLayout provides accessible collapsible sidebar for both LSA and RM with mobile drawer support", () => {
  const layoutSource = fs.readFileSync(
    path.resolve(import.meta.dirname, "../layouts/DashboardLayout.jsx"),
    "utf8"
  );
  assert.match(layoutSource, /id="employee-sidebar"/);
  assert.match(layoutSource, /sidebar-inner-toggle/);
  assert.match(layoutSource, /emp-theme-btn/);
  assert.match(layoutSource, /aria-controls="employee-sidebar"/);
  assert.match(layoutSource, /aria-expanded=\{isExpanded\}/);
  assert.match(layoutSource, /Expand sidebar/);
  assert.match(layoutSource, /Collapse sidebar/);
  assert.match(layoutSource, /Open navigation menu/);
  assert.match(layoutSource, /Close navigation menu/);
  assert.match(layoutSource, /Review Queue/);
  assert.match(layoutSource, /All Requests/);
  assert.match(layoutSource, /Loan Servicing Agent/);
  assert.match(layoutSource, /Relationship Manager/);
  assert.match(layoutSource, /aria-current=\{isActive \? "page" : undefined\}/);
  assert.match(layoutSource, /e\.key === "Escape"/);

  const themeCss = fs.readFileSync(
    path.resolve(import.meta.dirname, "../styles/theme.css"),
    "utf8"
  );
  assert.match(themeCss, /\.sidebar\.is-collapsed/);
  assert.match(themeCss, /\.sidebar\.is-mobile-open/);
  assert.match(themeCss, /:root\[data-theme="dark"\]/);
  assert.match(themeCss, /--surface-bg:\s*#071522/);
  assert.match(themeCss, /--sidebar-bg:\s*#050f19/);
  assert.match(themeCss, /--surface-card:\s*#102330/);
  assert.match(themeCss, /prefers-reduced-motion:\s*reduce/);
});

test("employee themeHelpers defaults to light, persists safely, and sets data-theme", () => {
  const data = new Map();
  const mockStorage = {
    getItem: (k) => (data.has(k) ? data.get(k) : null),
    setItem: (k, v) => data.set(k, v),
    removeItem: (k) => data.delete(k),
  };
  assert.equal(readStoredEmployeeTheme(mockStorage), "light");
  assert.equal(persistEmployeeTheme("dark", mockStorage), true);
  assert.equal(data.get(EMPLOYEE_THEME_STORAGE_KEY), "dark");
  assert.equal(readStoredEmployeeTheme(mockStorage), "dark");
  assert.equal(persistEmployeeTheme("light", mockStorage), true);
  assert.equal(data.has(EMPLOYEE_THEME_STORAGE_KEY), false);
  assert.equal(readStoredEmployeeTheme(mockStorage), "light");

  const throwingStorage = {
    getItem: () => { throw new Error("blocked"); },
    setItem: () => { throw new Error("blocked"); },
    removeItem: () => { throw new Error("blocked"); },
  };
  assert.equal(readStoredEmployeeTheme(throwingStorage), "light");
  assert.equal(persistEmployeeTheme("dark", throwingStorage), false);

  assert.equal(getNextEmployeeTheme("light"), "dark");
  assert.equal(getNextEmployeeTheme("dark"), "light");
  assert.equal(getEmployeeThemeLabel("light"), "Switch to dark mode");
  assert.equal(getEmployeeThemeLabel("dark"), "Switch to light mode");

  const attrs = {};
  const mockRoot = { setAttribute: (k, v) => { attrs[k] = v; }, style: {} };
  applyEmployeeThemeAttribute("dark", mockRoot);
  assert.equal(attrs["data-theme"], "dark");
  assert.equal(mockRoot.style.colorScheme, "dark");
});
