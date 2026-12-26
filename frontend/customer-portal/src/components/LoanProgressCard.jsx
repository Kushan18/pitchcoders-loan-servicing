import React, { useEffect, useId, useMemo, useState } from "react";
import { formatINR } from "../utils/formatters";
import {
  computeLoanProgress,
  formatAnnualRate,
  formatLoanTabLabel,
  formatShortDate,
  formatWholeINR,
} from "../utils/loanProgress";
import "../styles/loanProgressCard.css";

const SVG_WIDTH = 560;
const SVG_HEIGHT = 216;
const PAD_TOP = 10;
const PAD_BOTTOM = 206;

/**
 * Customer Portal Loan Progress Card.
 * Displays authenticated customer loan repayment progress with explicit distinction
 * between confirmed payment records, backend-authoritative values, and projected estimates.
 */
export function LoanProgressCard({ loans = [], paymentHistory = [] }) {
  const [selectedLoanId, setSelectedLoanId] = useState(loans[0]?.loan_id || "");
  const gradId = useId().replace(/:/g, "");

  useEffect(() => {
    if (!loans.length) {
      setSelectedLoanId("");
      return;
    }
    const stillExists = loans.some((l) => l.loan_id === selectedLoanId);
    if (!stillExists) {
      setSelectedLoanId(loans[0].loan_id);
    }
  }, [loans, selectedLoanId]);

  const activeLoan = useMemo(
    () => loans.find((l) => l.loan_id === selectedLoanId) || loans[0] || null,
    [loans, selectedLoanId]
  );

  const progress = useMemo(
    () => (activeLoan ? computeLoanProgress(activeLoan, paymentHistory) : null),
    [activeLoan, paymentHistory]
  );

  if (!activeLoan || !progress) {
    return null;
  }

  const {
    principal,
    annualRate,
    termMonths,
    emi,
    balances,
    actualBalances,
    paidCount,
    balanceLeft,
    hasBackendBalance,
    hasAuthoritativeBalanceHistory,
    paymentVariations,
    progressPct,
    nextDueDate,
  } = progress;

  const maxVal = principal > 0 ? principal : 1;
  const xFor = (i) => (i / termMonths) * SVG_WIDTH;
  const yFor = (val) => PAD_TOP + (1 - val / maxVal) * (PAD_BOTTOM - PAD_TOP);

  const paidPoints = [];
  for (let i = 0; i <= paidCount; i += 1) {
    paidPoints.push([xFor(i), yFor(actualBalances[i] ?? balances[i] ?? 0)]);
  }
  const paidLineD = paidPoints
    .map((pt, idx) => `${idx === 0 ? "M" : "L"}${pt[0].toFixed(1)} ${pt[1].toFixed(1)}`)
    .join(" ");

  const paidAreaD =
    paidCount > 0
      ? `${paidLineD} L${xFor(paidCount).toFixed(1)} ${PAD_BOTTOM} L0 ${PAD_BOTTOM} Z`
      : "";

  const remPoints = [[xFor(paidCount), yFor(balanceLeft)]];
  for (let i = paidCount + 1; i <= termMonths; i += 1) {
    remPoints.push([xFor(i), yFor(balances[i] ?? 0)]);
  }
  const remLineD = remPoints
    .map((pt, idx) => `${idx === 0 ? "M" : "L"}${pt[0].toFixed(1)} ${pt[1].toFixed(1)}`)
    .join(" ");

  const markerX = xFor(paidCount);
  const markerY = yFor(balanceLeft);

  const gridYs = [
    PAD_TOP,
    PAD_TOP + (PAD_BOTTOM - PAD_TOP) / 3,
    PAD_TOP + ((PAD_BOTTOM - PAD_TOP) * 2) / 3,
    PAD_BOTTOM,
  ];

  const firstVariation = paymentVariations[0] || null;
  const balanceLabel = hasBackendBalance ? "Balance left" : "Balance left (est.)";
  const paidLegend = hasAuthoritativeBalanceHistory
    ? "Actual balance history"
    : "Estimated balance paid down";

  return (
    <section className="lpc-card" aria-labelledby="lpc-heading">
      <div className="lpc-header">
        <h2 id="lpc-heading" className="lpc-title">
          How far you are in your loan
        </h2>
        <p className="lpc-subtitle">
          {hasAuthoritativeBalanceHistory
            ? "The solid line is your actual recorded balance. The dotted line is projected remaining balance."
            : "The solid line is estimated paid-down progress from the standard schedule. The dotted line is projected remaining balance."}
        </p>
      </div>

      <div className="lpc-tabs" role="tablist" aria-label="Select loan account">
        {loans.map((loan) => {
          const isActive = loan.loan_id === activeLoan.loan_id;
          return (
            <button
              key={loan.loan_id}
              type="button"
              role="tab"
              aria-selected={isActive}
              className={`lpc-tab${isActive ? " is-active" : ""}`}
              onClick={() => setSelectedLoanId(loan.loan_id)}
            >
              {formatLoanTabLabel(loan)}
            </button>
          );
        })}
      </div>

      <div className="lpc-body">
        <div className="lpc-chart-col">
          <svg
            viewBox={`0 0 ${SVG_WIDTH} ${SVG_HEIGHT}`}
            className="lpc-chart-svg"
            role="img"
            aria-label={`${activeLoan.loan_id} repayment curve showing ${paidCount} of ${termMonths} confirmed instalments paid and ${formatWholeINR(balanceLeft)} ${hasBackendBalance ? "remaining" : "estimated remaining"}`}
          >
            <defs>
              <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#35c2b3" stopOpacity="0.28" />
                <stop offset="100%" stopColor="#35c2b3" stopOpacity="0.04" />
              </linearGradient>
            </defs>

            {gridYs.map((gy) => (
              <line key={gy} x1="0" y1={gy.toFixed(1)} x2={SVG_WIDTH} y2={gy.toFixed(1)} className="lpc-grid-line" />
            ))}

            {paidAreaD && <path d={paidAreaD} fill={`url(#${gradId})`} />}
            {remLineD && <path d={remLineD} className="lpc-line-remaining" />}
            {paidLineD && <path d={paidLineD} className="lpc-line-paid" />}

            <circle cx={markerX.toFixed(1)} cy={markerY.toFixed(1)} r="6.5" className="lpc-marker" />
          </svg>

          <div className="lpc-axis-labels">
            <span>Start</span>
            <span className="lpc-legend">
              <span className="lpc-legend-item">
                <span className="lpc-legend-swatch lpc-swatch-solid" aria-hidden="true" />
                {paidLegend}
              </span>
              <span className="lpc-legend-item">
                <span className="lpc-legend-swatch lpc-swatch-dotted" aria-hidden="true" />
                Projected remaining
              </span>
            </span>
            <span>{termMonths} months</span>
          </div>
        </div>

        <div className="lpc-stats-col">
          <div className="lpc-balance-label">{balanceLabel}</div>
          <div className="lpc-balance-value">{formatWholeINR(balanceLeft)}</div>

          <div
            className="lpc-progress-track"
            role="progressbar"
            aria-valuemin={0}
            aria-valuemax={termMonths}
            aria-valuenow={paidCount}
            aria-label="Confirmed instalments paid"
          >
            <div className="lpc-progress-fill" style={{ width: `${progressPct.toFixed(1)}%` }} />
          </div>
          <div className="lpc-instalments">
            {paidCount} of {termMonths} instalments paid
          </div>

          <div className="lpc-metrics">
            <div>
              <div className="lpc-metric-label">Monthly EMI</div>
              <div className="lpc-metric-value">{formatINR(emi)}</div>
            </div>
            <div>
              <div className="lpc-metric-label">Next due date</div>
              <div className="lpc-metric-value">{formatShortDate(nextDueDate)}</div>
            </div>
            <div>
              <div className="lpc-metric-label">Interest rate</div>
              <div className="lpc-metric-value">{formatAnnualRate(annualRate)}</div>
            </div>
            <div>
              <div className="lpc-metric-label">Loan amount</div>
              <div className="lpc-metric-value">{formatWholeINR(principal)}</div>
            </div>
          </div>

          {!hasAuthoritativeBalanceHistory && (
            <p className={`lpc-disclaimer${firstVariation ? " is-warning" : ""}`} role="note">
              {firstVariation
                ? `Schedule estimate only: payment variation recorded on period ${firstVariation.period_number || paidCount} (${firstVariation.payment_change_reason || "EMI differs from standard schedule"}). Authoritative balance history is not yet exposed by the API.`
                : "Schedule estimate only — authoritative balance history is not yet exposed by the API."}
            </p>
          )}
        </div>
      </div>
    </section>
  );
}
