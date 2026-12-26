/**
 * Pure calculation and formatting helpers for the Customer Portal Loan Progress Card.
 *
 * IMPORTANT ACCURACY NOTE:
 * - Uses authenticated customer loan & payment records only (never hardcoded samples).
 * - Prefers authoritative backend fields (`calculated_emi`, `remaining_balance` /
 *   `outstanding_balance`, and per-payment `remaining_balance`) whenever provided.
 * - Because `/api/v1/customers/{customer_id}/overview` does not currently return an
 *   authoritative ledger balance history or revised interest-rate schedule, fallback
 *   balances are explicitly marked as *estimated* using integer-paise ROUND_HALF_UP
 *   arithmetic aligned with `backend/app/tools/loan_data_tool.py`, and any payment
 *   variations / interest-rate revisions in `payment_history` are flagged explicitly.
 */

const CONFIRMED_PAYMENT_STATUSES = new Set(["paid", "confirmed", "completed", "settled"]);
const REJECTED_PAYMENT_STATUSES = new Set(["pending", "unpaid", "failed", "reversed", "cancelled", "void"]);

/** Round a finite number to nearest integer paise (ROUND_HALF_UP for non-negative values). */
function toPaise(value) {
  return Math.floor(Math.max(0, Number(value || 0)) * 100 + 0.5 + Number.EPSILON);
}

function fromPaise(paise) {
  return paise / 100;
}

export function formatShortLoanType(loanType) {
  if (!loanType) return "Loan";
  const cleaned = String(loanType)
    .replace(/_/g, " ")
    .replace(/\bloan\b/gi, "")
    .trim();
  if (!cleaned) return "Loan";
  return cleaned.replace(/\b\w/g, (c) => c.toUpperCase());
}

export function formatLoanTabLabel(loan) {
  if (!loan) return "";
  return `${loan.loan_id} ${formatShortLoanType(loan.loan_type)}`;
}

export function formatWholeINR(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "Unavailable";
  const num = Number(value);
  return `₹${Math.round(num).toLocaleString("en-IN")}`;
}

export function formatAnnualRate(rate) {
  if (rate === null || rate === undefined || Number.isNaN(Number(rate))) return "Unavailable";
  const num = Number(rate);
  const formatted = Number.isInteger(num) ? String(num) : String(Number(num.toFixed(2)));
  return `${formatted}% a year`;
}

export function formatShortDate(isoDate) {
  if (!isoDate) return "Unavailable";
  const parsed = new Date(`${String(isoDate).slice(0, 10)}T00:00:00`);
  if (Number.isNaN(parsed.getTime())) return String(isoDate);
  const day = parsed.getDate();
  const month = parsed.toLocaleString("en-GB", { month: "short" });
  const year = parsed.getFullYear();
  return `${day} ${month} ${year}`;
}

/**
 * Determine whether a payment-history record represents a confirmed/paid instalment.
 * If an explicit `status` field is present, honor it strictly; otherwise require both
 * a non-empty `paid_date` and positive `amount_paid`.
 */
export function isConfirmedPayment(payment) {
  if (!payment) return false;
  if (payment.status !== undefined && payment.status !== null && String(payment.status).trim() !== "") {
    const normalized = String(payment.status).trim().toLowerCase();
    if (REJECTED_PAYMENT_STATUSES.has(normalized)) return false;
    return CONFIRMED_PAYMENT_STATUSES.has(normalized);
  }
  const hasPaidDate = Boolean(payment.paid_date && String(payment.paid_date).trim() !== "");
  const hasPositivePaid = Number(payment.amount_paid ?? payment.amount ?? 0) > 0;
  return hasPaidDate && hasPositivePaid;
}

/** Return unique confirmed payment records for the given loan, sorted by period number. */
export function getConfirmedPaymentsForLoan(loan, paymentHistory = []) {
  if (!loan?.loan_id || !Array.isArray(paymentHistory)) return [];
  const seen = new Set();
  const confirmed = [];
  for (const p of paymentHistory) {
    if (p?.loan_id !== loan.loan_id || !isConfirmedPayment(p)) continue;
    const dedupeKey = p.payment_id || (p.period_number !== undefined && p.period_number !== null ? `period:${p.period_number}` : null);
    if (dedupeKey && seen.has(dedupeKey)) continue;
    if (dedupeKey) seen.add(dedupeKey);
    confirmed.push(p);
  }
  confirmed.sort((a, b) => Number(a.period_number ?? 0) - Number(b.period_number ?? 0));
  return confirmed;
}

export function countPaidInstalments(loan, paymentHistory = []) {
  const termMonths = Math.max(0, Number(loan?.term_months || 0));
  const confirmed = getConfirmedPaymentsForLoan(loan, paymentHistory);
  return termMonths > 0 ? Math.min(termMonths, confirmed.length) : confirmed.length;
}

/**
 * Compute authoritative-first loan progress data for the Loan Progress Card.
 * Flags whether the balance is backend-provided or estimated from the standard schedule,
 * and detects payment variations or interest-rate revisions in payment history.
 */
export function computeLoanProgress(loan, paymentHistory = []) {
  const principal = Math.max(0, Number(loan?.principal || 0));
  const principalPaise = toPaise(principal);
  const annualRate = Number(loan?.annual_rate ?? 0);
  const termMonths = Math.max(1, Number(loan?.term_months || 1));
  const monthlyRate = annualRate / 100 / 12;

  const hasBackendEmi =
    loan?.calculated_emi !== null && loan?.calculated_emi !== undefined && !Number.isNaN(Number(loan.calculated_emi));
  const emi = hasBackendEmi
    ? Number(loan.calculated_emi)
    : loan?.stated_emi !== null && loan?.stated_emi !== undefined && !Number.isNaN(Number(loan.stated_emi))
      ? Number(loan.stated_emi)
      : monthlyRate > 0
        ? (principal * monthlyRate * Math.pow(1 + monthlyRate, termMonths)) /
          (Math.pow(1 + monthlyRate, termMonths) - 1)
        : principal / termMonths;
  const emiPaise = toPaise(emi);

  // Integer-paise amortization loop mirroring ROUND_HALF_UP discipline of loan_data_tool.py
  const balances = [principal];
  let outstandingPaise = principalPaise;
  for (let i = 1; i <= termMonths; i += 1) {
    const interestPaise = Math.floor(outstandingPaise * monthlyRate + 0.5 + Number.EPSILON);
    if (emiPaise >= outstandingPaise + interestPaise || i === termMonths) {
      outstandingPaise = 0;
    } else {
      const principalPortionPaise = emiPaise - interestPaise;
      outstandingPaise = Math.max(0, outstandingPaise - principalPortionPaise);
    }
    balances.push(fromPaise(outstandingPaise));
  }

  const confirmedPayments = getConfirmedPaymentsForLoan(loan, paymentHistory);
  const paidCount = Math.min(termMonths, confirmedPayments.length);

  // Detect variations (interest-rate revisions, step-ups, prepayments, or EMI deltas > ₹0.05)
  const paymentVariations = confirmedPayments.filter((p) => {
    const hasReason = Boolean(p.payment_change_reason && String(p.payment_change_reason).trim() !== "");
    const paidAmt = Number(p.amount_paid ?? p.amount ?? 0);
    const differsFromEmi = hasBackendEmi && Math.abs(paidAmt - emi) > 0.05;
    return hasReason || differsFromEmi;
  });

  // Prefer authoritative backend remaining balance if the API exposes it
  const backendLoanBalance =
    loan?.remaining_balance !== undefined && loan?.remaining_balance !== null && !Number.isNaN(Number(loan.remaining_balance))
      ? Number(loan.remaining_balance)
      : loan?.outstanding_balance !== undefined &&
          loan?.outstanding_balance !== null &&
          !Number.isNaN(Number(loan.outstanding_balance))
        ? Number(loan.outstanding_balance)
        : null;

  const hasBackendBalance = backendLoanBalance !== null;
  const balanceLeft = hasBackendBalance ? backendLoanBalance : (balances[paidCount] ?? 0);

  // Build actual-vs-projected curve arrays cleanly
  const actualBalances = [principal];
  for (let i = 1; i <= paidCount; i += 1) {
    const payment = confirmedPayments[i - 1];
    if (
      payment?.remaining_balance !== undefined &&
      payment?.remaining_balance !== null &&
      !Number.isNaN(Number(payment.remaining_balance))
    ) {
      actualBalances.push(Number(payment.remaining_balance));
    } else if (i === paidCount && hasBackendBalance) {
      actualBalances.push(backendLoanBalance);
    } else {
      actualBalances.push(balances[i] ?? 0);
    }
  }

  const hasAuthoritativeBalanceHistory =
    confirmedPayments.length > 0 &&
    confirmedPayments.every(
      (p) => p?.remaining_balance !== undefined && p?.remaining_balance !== null && !Number.isNaN(Number(p.remaining_balance))
    );

  const progressPct = termMonths > 0 ? Math.min(100, Math.max(0, (paidCount / termMonths) * 100)) : 0;

  return {
    principal,
    annualRate,
    termMonths,
    emi,
    hasBackendEmi,
    balances,
    actualBalances,
    paidCount,
    balanceLeft,
    hasBackendBalance,
    hasAuthoritativeBalanceHistory,
    paymentVariations,
    progressPct,
    nextDueDate: loan?.original_due_date || null,
  };
}
