/**
 * Display and view-model helpers for the Customer Portal Loan Progress Card.
 *
 * The backend API (`/api/v1/customers/{customer_id}/overview`) is the sole source
 * of truth for outstanding balances, interest/principal splits, paid instalment counts,
 * and forward projected schedules. This module NEVER calculates or invents loan
 * balances in the browser.
 */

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
 * Normalize backend-authoritative `loan.loan_progress` for rendering.
 * Returns null values when the backend has not supplied verified balance history —
 * never fabricates historical points or estimates balances client-side.
 */
export function buildLoanProgressView(loan) {
  if (!loan) return null;
  const bp = loan.loan_progress || null;
  const principal = Number(bp?.principal ?? loan.principal ?? 0);
  const termMonths = Math.max(1, Number(bp?.term_months ?? loan.term_months ?? 1));
  const annualRate = bp?.applicable_annual_rate ?? loan.annual_rate ?? null;
  const emi = bp?.emi ?? loan.calculated_emi ?? loan.stated_emi ?? null;
  const nextDueDate = bp?.next_due_date ?? loan.original_due_date ?? null;

  if (!bp) {
    return {
      loanId: loan.loan_id,
      principal,
      termMonths,
      annualRate,
      emi,
      nextDueDate,
      paidInstalments: Number(loan.paid_instalments ?? 0),
      balanceStatus: "unavailable",
      currentBalance: null,
      lastVerifiedBalance: null,
      lastVerifiedPeriod: 0,
      isPaidOff: false,
      progressPct: 0,
      recordedPoints: [],
      projectedPoints: [],
      missingData: [],
    };
  }

  const paidInstalments = Math.max(0, Number(bp.paid_instalments ?? 0));
  const recordedPoints = Array.isArray(bp.recorded_balance_points) ? bp.recorded_balance_points : [];
  const projectedPoints = Array.isArray(bp.projected_balance_points) ? bp.projected_balance_points : [];
  const progressPct = termMonths > 0 ? Math.min(100, Math.max(0, (paidInstalments / termMonths) * 100)) : 0;

  return {
    loanId: loan.loan_id,
    principal,
    termMonths,
    annualRate,
    emi,
    nextDueDate,
    paidInstalments,
    balanceStatus: bp.balance_status || "unavailable",
    currentBalance: bp.current_balance ?? null,
    lastVerifiedBalance: bp.last_verified_balance ?? null,
    lastVerifiedPeriod: Number(bp.last_verified_period ?? 0),
    isPaidOff: Boolean(bp.is_paid_off),
    progressPct,
    recordedPoints,
    projectedPoints,
    missingData: Array.isArray(bp.missing_data) ? bp.missing_data : [],
  };
}
