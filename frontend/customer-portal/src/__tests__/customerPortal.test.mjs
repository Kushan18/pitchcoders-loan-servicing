import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { parseBearerToken, isTokenExpired } from "../utils/tokenAuth.js";
import { OFFICIAL_REQUEST_TYPES, formatINR, getCustomerCurrentStatusSummary, getStatusVariant, isFinalizedStatus } from "../utils/formatters.js";
import { apiRequest } from "../services/apiClient.js";
import {
  CUSTOMER_DEMO_ACCOUNTS,
  GENERIC_LOGIN_ERROR,
  getLoginErrorMessage,
  hasEligibleLoans,
  isDemoModeEnabled,
  isDevTokenEnabled,
} from "../utils/loginHelpers.js";
import {
  buildLoanProgressView,
  formatAnnualRate,
  formatLoanTabLabel,
  formatShortDate,
  formatWholeINR,
} from "../utils/loanProgress.js";
import {
  TOP_NAV_TABS,
  getCustomerInitials,
  resolveActiveNavKey,
  shouldShowBadge,
} from "../utils/topNavHelpers.js";
import {
  THEME_MODES,
  THEME_STORAGE_KEY,
  applyThemeAttribute,
  getNextToggleTheme,
  getThemeToggleLabel,
  normalizeThemeMode,
  persistThemeMode,
  readStoredThemeMode,
  resolveEffectiveTheme,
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

test("parseBearerToken parses valid 3-part backend JWT format cleanly", () => {
  const now = Math.floor(Date.now() / 1000);
  const tok = makeJwtFixture({
    customer_id: "CUST-001",
    env: "development",
    exp: now + 3600,
    iat: now,
    role: "customer",
    sub: "cust-1",
  });
  const parsed = parseBearerToken(`Bearer ${tok}`);
  assert.equal(parsed.actorId, "cust-1");
  assert.equal(parsed.role, "customer");
  assert.equal(parsed.customerId, "CUST-001");
  assert.equal(parsed.env, "development");
  assert.equal(isTokenExpired(parsed), false);
});

test("parseBearerToken rejects expired, malformed, missing-claim, and non-customer tokens", () => {
  const now = Math.floor(Date.now() / 1000);

  // Old 2-part format must be rejected cleanly
  assert.throws(
    () => parseBearerToken(`${b64UrlJson({ sub: "cust-1", role: "customer", customer_id: "CUST-001", exp: now + 600 })}.sig`),
    /Invalid token format/i
  );

  // Empty / non-JWT input
  assert.throws(() => parseBearerToken(""), /enter a signed Bearer token/i);
  assert.throws(() => parseBearerToken("not-a-valid-token"), /Invalid token format/i);

  // Unsupported header alg
  assert.throws(
    () =>
      parseBearerToken(
        makeJwtFixture(
          { sub: "cust-1", role: "customer", customer_id: "CUST-001", exp: now + 600 },
          { alg: "none", typ: "JWT" }
        )
      ),
    /header algorithm/i
  );

  // Missing sub / exp / customer_id
  assert.throws(
    () => parseBearerToken(makeJwtFixture({ role: "customer", customer_id: "CUST-001", exp: now + 600 })),
    /sub/i
  );
  assert.throws(
    () => parseBearerToken(makeJwtFixture({ sub: "cust-1", role: "customer", customer_id: "CUST-001" })),
    /exp/i
  );
  assert.throws(
    () => parseBearerToken(makeJwtFixture({ sub: "cust-1", role: "customer", customer_id: null, exp: now + 600 })),
    /customer_id/i
  );

  // Expired token
  assert.throws(
    () => parseBearerToken(makeJwtFixture({ sub: "cust-1", role: "customer", customer_id: "CUST-001", exp: now - 60 })),
    /expired/i
  );

  // Incorrect role for customer portal
  assert.throws(
    () => parseBearerToken(makeJwtFixture({ sub: "lsa-1", role: "loan_servicing_agent", customer_id: null, exp: now + 600 })),
    /requires a 'customer' role/i
  );
});

test("official request types and formatters cover all five workflows", () => {
  assert.equal(OFFICIAL_REQUEST_TYPES.length, 5);
  assert.deepEqual(
    OFFICIAL_REQUEST_TYPES.map((r) => r.id),
    ["payment_change", "payment_deferral", "payment_date_change", "loan_modification", "documents_needed"]
  );
  assert.match(formatINR(8791.59), /8,791\.59/);
  assert.equal(formatINR(null), "Unavailable");
  assert.equal(getStatusVariant("approved"), "success");
  assert.equal(getStatusVariant("rejected"), "danger");
  assert.equal(getStatusVariant("awaiting_info"), "warning");
});

test("apiRequest propagates AbortError when aborted by caller rather than misreporting timeout", async () => {
  const controller = new AbortController();
  controller.abort();
  await assert.rejects(
    () => apiRequest("/api/v1/health", { signal: controller.signal }),
    (err) => err.name === "AbortError" && !/timed out/i.test(err.message)
  );
});

test("customer final decision status summary and finalized check distinguish RM outcomes from pending states", () => {
  assert.equal(isFinalizedStatus("approved"), true);
  assert.equal(isFinalizedStatus("rejected"), true);
  assert.equal(isFinalizedStatus("resolved"), true);
  assert.equal(isFinalizedStatus("awaiting_approval"), false);
  assert.equal(isFinalizedStatus("awaiting_info"), false);

  const approved = getCustomerCurrentStatusSummary({ status: "approved", lsa_review_completed: true });
  assert.equal(approved.variant, "success");
  assert.equal(approved.message, "RM approval recorded.");

  const rejected = getCustomerCurrentStatusSummary({ status: "rejected", lsa_review_completed: true });
  assert.equal(rejected.variant, "danger");
  assert.equal(rejected.message, "RM rejection recorded.");

  const resolved = getCustomerCurrentStatusSummary({ status: "resolved", lsa_review_completed: true });
  assert.equal(resolved.variant, "success");
  assert.equal(resolved.message, "Final servicing resolution recorded.");

  const overviewSource = fs.readFileSync(
    path.resolve(import.meta.dirname, "../pages/DashboardOverviewPage.jsx"),
    "utf8"
  );
  assert.match(overviewSource, /resolvedCount/);
  assert.match(overviewSource, /resolved/);

  const pendingRm = getCustomerCurrentStatusSummary({ status: "awaiting_approval", lsa_review_completed: true });
  assert.match(pendingRm.message, /Pending Relationship Manager final decision/i);

  const pendingLsa = getCustomerCurrentStatusSummary({ status: "awaiting_approval", lsa_review_completed: false });
  assert.match(pendingLsa.message, /Pending mandatory Loan Servicing Agent review/i);

  const awaitingInfo = getCustomerCurrentStatusSummary({ status: "awaiting_info" });
  assert.equal(awaitingInfo.variant, "warning");
  assert.match(awaitingInfo.message, /Pending your clarification/i);
});

test("customer login stays strictly customer-only with safe demo/dev gating and generic errors", () => {
  assert.equal(getLoginErrorMessage({ status: 401, message: "Invalid username" }), GENERIC_LOGIN_ERROR);
  assert.equal(getLoginErrorMessage({ status: 403, message: "Forbidden" }), GENERIC_LOGIN_ERROR);
  assert.match(getLoginErrorMessage({ status: 423, message: "Account temporarily locked" }), /locked/i);
  assert.match(getLoginErrorMessage({ status: 429, message: "Too many login attempts" }), /too many/i);

  assert.equal(isDemoModeEnabled({}), false);
  assert.equal(isDemoModeEnabled({ VITE_DEMO_MODE: "false" }), false);
  assert.equal(isDemoModeEnabled({ VITE_DEMO_MODE: "true" }), true);

  assert.equal(isDevTokenEnabled({ DEV: false, VITE_ENABLE_DEV_TOKEN: "true" }), false);
  assert.equal(isDevTokenEnabled({ DEV: true }), false);
  assert.equal(isDevTokenEnabled({ DEV: true, VITE_ENABLE_DEV_TOKEN: "true" }), true);

  // Customer demo list has ONLY customer accounts with expected labels
  assert.deepEqual(
    CUSTOMER_DEMO_ACCOUNTS,
    [
      { username: "cust001", label: "Customer with loan" },
      { username: "cust002", label: "Customer with loan" },
      { username: "cust028", label: "Customer, no linked loan" },
    ]
  );
  assert.equal(hasEligibleLoans({ loans: [] }), false);
  assert.equal(hasEligibleLoans({ loans: [{ loan_id: "LOAN-001" }] }), true);

  const envDevLines = fs
    .readFileSync(path.resolve(import.meta.dirname, "../../.env.development"), "utf8")
    .split(/\r?\n/)
    .filter((line) => line.trim() && !line.trim().startsWith("#"))
    .join("\n");
  assert.match(envDevLines, /^VITE_DEMO_MODE=true$/m);
  assert.doesNotMatch(envDevLines, /PASSWORD|SECRET|TOKEN/i);

  const loginSource = fs.readFileSync(
    path.resolve(import.meta.dirname, "../components/TokenLoginView.jsx"),
    "utf8"
  );
  assert.match(loginSource, /Your loan, in plain numbers\./);
  assert.match(loginSource, /<summary>Demo Accounts<\/summary>/);
  assert.match(loginSource, /import\.meta\.env\.DEV && import\.meta\.env\.VITE_DEMO_MODE === "true"/);
  assert.match(loginSource, /setUsername\(acc\.username\);\s*setPassword\("DemoCustomer@2026"\);/);
  assert.match(loginSource, /LoanBalanceChart/);
  assert.doesNotMatch(loginSource, /fakeAuth|DemoEmployee@2026|lsa01|rm01|fonts\.googleapis\.com/i);
  assert.doesNotMatch(loginSource, /data-role="employee"|Employee<\/button>/i);
});

test("LoanProgressCard consumes backend loan_progress directly without fabricating points or technical warnings", () => {
  const loanVerified = {
    loan_id: "LOAN-002",
    loan_type: "home_loan",
    principal: 1200000,
    annual_rate: 8.75,
    term_months: 120,
    calculated_emi: 15039.21,
    original_due_date: "2026-12-28",
    loan_progress: {
      principal: 1200000,
      applicable_annual_rate: 8.75,
      term_months: 120,
      emi: 15039.21,
      next_due_date: "2026-12-28",
      paid_instalments: 4,
      balance_status: "verified",
      current_balance: 1174566.67,
      last_verified_balance: 1174566.67,
      last_verified_period: 4,
      is_paid_off: false,
      recorded_balance_points: [
        { period: 0, balance: 1200000 },
        { period: 1, balance: 1193710.79 },
        { period: 4, balance: 1174566.67 },
      ],
      projected_balance_points: [
        { period: 4, balance: 1174566.67 },
        { period: 120, balance: 0 },
      ],
      missing_data: [],
    },
  };
  const v = buildLoanProgressView(loanVerified);
  assert.equal(v.balanceStatus, "verified");
  assert.equal(v.currentBalance, 1174566.67);
  assert.equal(formatWholeINR(v.currentBalance), "₹11,74,567");
  assert.equal(formatAnnualRate(v.annualRate), "8.75% a year");
  assert.equal(formatShortDate(v.nextDueDate), "28 Dec 2026");
  assert.equal(formatLoanTabLabel(loanVerified), "LOAN-002 Home");
  assert.equal(v.recordedPoints.length, 3);
  assert.equal(v.projectedPoints.length, 2);

  // Incomplete rate history keeps ONLY backend-verified points and returns null current balance
  const incomplete = buildLoanProgressView({
    loan_id: "LOAN-001",
    loan_type: "personal_loan",
    principal: 100000,
    annual_rate: 10,
    term_months: 12,
    loan_progress: {
      principal: 100000,
      applicable_annual_rate: 10,
      term_months: 12,
      emi: 8791.59,
      paid_instalments: 4,
      balance_status: "incomplete_rate_history",
      current_balance: null,
      last_verified_balance: 75925.71,
      last_verified_period: 3,
      recorded_balance_points: [
        { period: 0, balance: 100000 },
        { period: 3, balance: 75925.71 },
      ],
      projected_balance_points: [],
      missing_data: ["Missing revised rate"],
    },
  });
  assert.equal(incomplete.currentBalance, null);
  assert.equal(incomplete.lastVerifiedBalance, 75925.71);
  assert.equal(incomplete.projectedPoints.length, 0);

  // Confirm exact removed technical warning text is absent from card source and legend labels are clean
  const cardSource = fs.readFileSync(
    path.resolve(import.meta.dirname, "../components/LoanProgressCard.jsx"),
    "utf8"
  );
  assert.doesNotMatch(
    cardSource,
    /Schedule estimate only: payment variation recorded on period 4 \(Interest rate revision during loan term\)\. Authoritative balance history is not yet exposed by the API\./
  );
  assert.match(cardSource, /Recorded balance/);
  assert.match(cardSource, /Projected balance/);

  // Missing backend loan_progress returns zero fabricated chart points
  const noBackend = buildLoanProgressView({
    loan_id: "LOAN-003",
    loan_type: "personal_loan",
    principal: 50000,
    term_months: 12,
  });
  assert.equal(noBackend.balanceStatus, "unavailable");
  assert.deepEqual(noBackend.recordedPoints, []);
  assert.deepEqual(noBackend.projectedPoints, []);
});

test("TopNav replaces sidebar with accessible horizontal navigation and dynamic customer data", () => {
  assert.deepEqual(
    TOP_NAV_TABS.map((t) => t.label),
    ["Overview", "Loans and payments", "My requests"]
  );
  assert.equal(resolveActiveNavKey("overview"), "overview");
  assert.equal(resolveActiveNavKey("request-detail"), "requests");
  assert.equal(resolveActiveNavKey("loans"), "loans");

  assert.equal(getCustomerInitials("Aarav Sharma", "CUST-001"), "AS");
  assert.equal(getCustomerInitials("Shruti Pillai", "CUST-028"), "SP");
  assert.equal(getCustomerInitials("", "CUST-002"), "CU");
  assert.equal(getCustomerInitials("", ""), "C");

  // Badges hidden when count is missing, null, undefined, NaN, or 0
  assert.equal(shouldShowBadge(undefined), false);
  assert.equal(shouldShowBadge(null), false);
  assert.equal(shouldShowBadge(0), false);
  assert.equal(shouldShowBadge(NaN), false);
  assert.equal(shouldShowBadge(13), true);
  assert.equal(shouldShowBadge(25), true);

  const topNavSource = fs.readFileSync(
    path.resolve(import.meta.dirname, "../components/TopNav.jsx"),
    "utf8"
  );
  assert.match(topNavSource, /aria-current=\{isCurrent \? "page" : undefined\}/);
  assert.match(topNavSource, /aria-expanded=\{menuOpen\}/);
  assert.match(topNavSource, /e\.key === "Escape"/);
  assert.match(topNavSource, /avatarBtnRef\.current\?\.focus\(\)/);
  assert.match(topNavSource, /\+ New request/);
  assert.match(topNavSource, /onLogout/);
  assert.doesNotMatch(topNavSource, /Aarav Sharma|CUST-001|>13<|>25<|location\.hash|fonts\.googleapis\.com/i);

  const layoutSource = fs.readFileSync(
    path.resolve(import.meta.dirname, "../layouts/PortalLayout.jsx"),
    "utf8"
  );
  assert.match(layoutSource, /<TopNav/);
  assert.doesNotMatch(layoutSource, /className="sidebar"|<aside/);
});

test("themeHelpers safely persists theme mode, defaults to light, handles errors, and syncs TopNav toggle controls", () => {
  assert.deepEqual(THEME_MODES, ["auto", "light", "dark"]);
  assert.equal(normalizeThemeMode("dark"), "dark");
  assert.equal(normalizeThemeMode("light"), "light");
  assert.equal(normalizeThemeMode("auto"), "auto");
  assert.equal(normalizeThemeMode("invalid"), "light");

  // Mock working localStorage
  const data = new Map();
  const mockStorage = {
    getItem: (k) => (data.has(k) ? data.get(k) : null),
    setItem: (k, v) => data.set(k, v),
    removeItem: (k) => data.delete(k),
  };
  assert.equal(readStoredThemeMode(mockStorage), "light");
  assert.equal(persistThemeMode("dark", mockStorage), true);
  assert.equal(data.get(THEME_STORAGE_KEY), "dark");
  assert.equal(readStoredThemeMode(mockStorage), "dark");
  assert.equal(persistThemeMode("auto", mockStorage), true);
  assert.equal(data.get(THEME_STORAGE_KEY), "auto");
  assert.equal(readStoredThemeMode(mockStorage), "auto");
  assert.equal(persistThemeMode("light", mockStorage), true);
  assert.equal(data.has(THEME_STORAGE_KEY), false);
  assert.equal(readStoredThemeMode(mockStorage), "light");

  // Mock throwing localStorage (private browsing / restricted storage)
  const throwingStorage = {
    getItem: () => { throw new Error("blocked"); },
    setItem: () => { throw new Error("blocked"); },
    removeItem: () => { throw new Error("blocked"); },
  };
  assert.equal(readStoredThemeMode(throwingStorage), "light");
  assert.equal(persistThemeMode("dark", throwingStorage), false);

  assert.equal(resolveEffectiveTheme("auto", "dark"), "dark");
  assert.equal(resolveEffectiveTheme("auto", "light"), "light");
  assert.equal(resolveEffectiveTheme("light", "dark"), "light");
  assert.equal(resolveEffectiveTheme("dark", "light"), "dark");
  assert.equal(getNextToggleTheme("light"), "dark");
  assert.equal(getNextToggleTheme("dark"), "light");
  assert.equal(getThemeToggleLabel("light"), "Switch to dark mode");
  assert.equal(getThemeToggleLabel("dark"), "Switch to light mode");

  const attrs = {};
  const mockRoot = {
    setAttribute: (k, v) => { attrs[k] = v; },
    style: {},
  };
  applyThemeAttribute("dark", mockRoot);
  assert.equal(attrs["data-theme"], "dark");
  assert.equal(mockRoot.style.colorScheme, "dark");

  const topNavSource = fs.readFileSync(
    path.resolve(import.meta.dirname, "../components/TopNav.jsx"),
    "utf8"
  );
  assert.match(topNavSource, /cp-theme-btn/);
  assert.match(topNavSource, /cp-theme-moon/);
  assert.match(topNavSource, /cp-theme-sun/);
  assert.doesNotMatch(topNavSource, /cp-theme-seg/);
});
