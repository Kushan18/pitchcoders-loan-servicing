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
  computeLoanProgress,
  formatAnnualRate,
  formatLoanTabLabel,
  formatShortDate,
  formatWholeINR,
} from "../utils/loanProgress.js";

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
  assert.match(loginSource, /setUsername\(acc\.username\);\s*setPassword\(""\);/);
  assert.match(loginSource, /LoanBalanceChart/);
  assert.doesNotMatch(loginSource, /fakeAuth|DemoCustomer@2026|DemoEmployee@2026|lsa01|rm01|fonts\.googleapis\.com/i);
  assert.doesNotMatch(loginSource, /data-role="employee"|Employee<\/button>/i);
});

test("computeLoanProgress calculates real amortization balance, labels, and instalments paid", () => {
  const loan1 = {
    loan_id: "LOAN-001",
    loan_type: "personal_loan",
    principal: 100000,
    annual_rate: 10.0,
    term_months: 12,
    calculated_emi: 8791.59,
    original_due_date: "2026-12-25",
  };
  const payments = [
    { loan_id: "LOAN-001", paid_date: "2026-09-14", amount_paid: 8791.59 },
    { loan_id: "LOAN-001", paid_date: "2026-10-14", amount_paid: 8791.59 },
    { loan_id: "LOAN-001", paid_date: "2026-11-14", amount_paid: 8791.59 },
    { loan_id: "LOAN-001", paid_date: "2026-12-14", amount_paid: 9120.0 },
    { loan_id: "LOAN-002", paid_date: "2026-09-14", amount_paid: 15039.21 },
  ];
  const progress = computeLoanProgress(loan1, payments);
  assert.equal(progress.paidCount, 4);
  assert.equal(progress.termMonths, 12);
  assert.equal(formatWholeINR(progress.balanceLeft), "₹67,767");
  assert.equal(formatWholeINR(progress.principal), "₹1,00,000");
  assert.equal(formatAnnualRate(progress.annualRate), "10% a year");
  assert.equal(formatShortDate(progress.nextDueDate), "25 Dec 2026");
  assert.equal(formatLoanTabLabel(loan1), "LOAN-001 Personal");
  assert.equal(
    formatLoanTabLabel({ loan_id: "LOAN-002", loan_type: "home_loan" }),
    "LOAN-002 Home"
  );
  assert.equal(Math.round(progress.progressPct), 33);

  const zeroPaid = computeLoanProgress(loan1, []);
  assert.equal(zeroPaid.paidCount, 0);
  assert.equal(formatWholeINR(zeroPaid.balanceLeft), "₹1,00,000");

  // Payment variation detection + confirmed-status filtering + backend balance preference
  const varied = computeLoanProgress(loan1, [
    ...payments.slice(0, 3),
    {
      payment_id: "PAY-0004",
      loan_id: "LOAN-001",
      period_number: 4,
      paid_date: "2026-12-14",
      amount_paid: 9120.0,
      payment_change_reason: "Interest rate revision during loan term",
    },
    {
      payment_id: "PAY-0005-PEND",
      loan_id: "LOAN-001",
      period_number: 5,
      status: "pending",
      paid_date: "",
      amount_paid: 0,
    },
    {
      payment_id: "PAY-0004",
      loan_id: "LOAN-001",
      period_number: 4,
      paid_date: "2026-12-14",
      amount_paid: 9120.0,
    },
  ]);
  assert.equal(varied.paidCount, 4);
  assert.equal(varied.hasBackendBalance, false);
  assert.equal(varied.hasAuthoritativeBalanceHistory, false);
  assert.equal(varied.paymentVariations.length, 1);
  assert.equal(varied.paymentVariations[0].period_number, 4);

  const backendBal = computeLoanProgress({ ...loan1, remaining_balance: 65432.1 }, payments);
  assert.equal(backendBal.hasBackendBalance, true);
  assert.equal(backendBal.balanceLeft, 65432.1);
});
