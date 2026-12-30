import React, { useEffect, useId, useMemo, useRef, useState } from "react";
import { formatINR } from "../utils/formatters";
import {
  buildLoanProgressView,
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

function prefersReducedMotion() {
  return (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

/**
 * Interpolates strictly along backend-authoritative recorded balance points.
 * Never fabricates or extrapolates balances beyond what the backend supplied.
 */
function sampleRecordedSeries(recordedPoints, eased) {
  if (!recordedPoints.length) {
    return { points: [], head: null };
  }
  if (recordedPoints.length === 1 || eased >= 1) {
    return { points: recordedPoints, head: recordedPoints[recordedPoints.length - 1] };
  }

  const startPeriod = Number(recordedPoints[0].period);
  const endPeriod = Number(recordedPoints[recordedPoints.length - 1].period);
  if (endPeriod <= startPeriod || eased <= 0) {
    const first = { period: startPeriod, balance: Number(recordedPoints[0].balance) };
    return { points: [first], head: first };
  }

  const targetPeriod = startPeriod + (endPeriod - startPeriod) * eased;
  const points = [];
  for (let i = 0; i < recordedPoints.length; i += 1) {
    const curr = recordedPoints[i];
    const currPeriod = Number(curr.period);
    if (currPeriod <= targetPeriod) {
      points.push({ period: currPeriod, balance: Number(curr.balance) });
    } else {
      const prev = recordedPoints[Math.max(0, i - 1)];
      const prevPeriod = Number(prev.period);
      const prevBal = Number(prev.balance);
      const currBal = Number(curr.balance);
      const span = currPeriod - prevPeriod;
      const frac = span > 0 ? (targetPeriod - prevPeriod) / span : 0;
      const head = { period: targetPeriod, balance: prevBal + (currBal - prevBal) * frac };
      points.push(head);
      return { points, head };
    }
  }

  return { points: recordedPoints, head: recordedPoints[recordedPoints.length - 1] };
}

/**
 * Customer Portal Loan Progress Card.
 * Renders authoritative backend-calculated recorded balances and forward projections.
 * Never invents missing interest rates, historical points, or client-side balances.
 */
export function LoanProgressCard({ loans = [] }) {
  const [selectedLoanId, setSelectedLoanId] = useState(loans[0]?.loan_id || "");
  const gradId = useId().replace(/:/g, "");
  const [anim, setAnim] = useState(() => {
    const reduced = prefersReducedMotion();
    return { loanId: loans[0]?.loan_id || "", progress: reduced ? 1 : 0, done: reduced };
  });
  const rafRef = useRef(0);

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

  const view = useMemo(() => (activeLoan ? buildLoanProgressView(activeLoan) : null), [activeLoan]);

  const activeLoanId = activeLoan?.loan_id || "";
  const paidForTiming = view?.paidInstalments ?? 0;

  useEffect(() => {
    cancelAnimationFrame(rafRef.current);
    if (!activeLoanId) return undefined;

    if (prefersReducedMotion()) {
      setAnim({ loanId: activeLoanId, progress: 1, done: true });
      return undefined;
    }

    setAnim({ loanId: activeLoanId, progress: 0, done: false });

    const duration = Math.min(2200, 900 + paidForTiming * 160);
    const start = performance.now();

    const step = (now) => {
      const t = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - t, 3);
      if (t < 1) {
        setAnim({ loanId: activeLoanId, progress: eased, done: false });
        rafRef.current = requestAnimationFrame(step);
      } else {
        setAnim({ loanId: activeLoanId, progress: 1, done: true });
      }
    };

    rafRef.current = requestAnimationFrame(step);
    return () => cancelAnimationFrame(rafRef.current);
  }, [activeLoanId, paidForTiming]);

  const reducedNow = prefersReducedMotion();
  const animProgress = anim.loanId === activeLoanId ? anim.progress : reducedNow ? 1 : 0;
  const animDone = anim.loanId === activeLoanId ? anim.done : reducedNow;

  if (!activeLoan || !view) {
    return null;
  }

  const {
    principal,
    termMonths,
    annualRate,
    emi,
    nextDueDate,
    paidInstalments,
    balanceStatus,
    currentBalance,
    lastVerifiedBalance,
    lastVerifiedPeriod,
    progressPct,
    recordedPoints,
    projectedPoints,
  } = view;

  const isVerified = balanceStatus === "verified" || balanceStatus === "paid_off";
  const isIncompleteRate = balanceStatus === "incomplete_rate_history";
  const displayBalance = isVerified ? currentBalance : lastVerifiedBalance;
  const balanceLabel = isVerified
    ? balanceStatus === "paid_off"
      ? "Balance left (paid off)"
      : "Balance left"
    : lastVerifiedBalance !== null
      ? `Last verified balance (after instalment ${lastVerifiedPeriod})`
      : "Balance unavailable";

  const maxBalance = Math.max(
    principal || 0,
    ...recordedPoints.map((p) => Number(p.balance || 0)),
    ...projectedPoints.map((p) => Number(p.balance || 0)),
    1
  );
  const xFor = (period) => (period / termMonths) * SVG_WIDTH;
  const yFor = (val) => PAD_TOP + (1 - Number(val) / maxBalance) * (PAD_BOTTOM - PAD_TOP);

  const { points: visibleRecordedPoints, head: visibleHead } = animDone
    ? { points: recordedPoints, head: recordedPoints[recordedPoints.length - 1] || null }
    : sampleRecordedSeries(recordedPoints, animProgress);

  const recordedLineD = visibleRecordedPoints
    .map((pt, idx) => `${idx === 0 ? "M" : "L"}${xFor(pt.period).toFixed(1)} ${yFor(pt.balance).toFixed(1)}`)
    .join(" ");

  const recordedAreaD =
    visibleRecordedPoints.length > 1 && visibleHead
      ? `${recordedLineD} L${xFor(visibleHead.period).toFixed(1)} ${PAD_BOTTOM} L${xFor(visibleRecordedPoints[0].period).toFixed(1)} ${PAD_BOTTOM} Z`
      : "";

  const projectedLineD = projectedPoints
    .map((pt, idx) => `${idx === 0 ? "M" : "L"}${xFor(pt.period).toFixed(1)} ${yFor(pt.balance).toFixed(1)}`)
    .join(" ");

  const shownBalance =
    displayBalance === null
      ? null
      : animDone || recordedPoints.length < 2 || !visibleHead
        ? displayBalance
        : visibleHead.balance;

  const shownPaidInstalments = animDone ? paidInstalments : Math.round(paidInstalments * animProgress);
  const shownProgressPct = animDone ? progressPct : progressPct * animProgress;

  const gridYs = [
    PAD_TOP,
    PAD_TOP + (PAD_BOTTOM - PAD_TOP) / 3,
    PAD_TOP + ((PAD_BOTTOM - PAD_TOP) * 2) / 3,
    PAD_BOTTOM,
  ];

  const hasChartData = recordedPoints.length > 0 || projectedPoints.length > 0;

  return (
    <section className="lpc-card" aria-labelledby="lpc-heading">
      <div className="lpc-header">
        <h2 id="lpc-heading" className="lpc-title">
          How far you are in your loan
        </h2>
        <p className="lpc-subtitle">
          {isIncompleteRate
            ? "Showing verified recorded balances only. Updated balance will appear once the latest rate revision is confirmed."
            : "The solid line is your recorded balance. The dotted line is your projected balance."}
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
          {hasChartData ? (
            <svg
              viewBox={`0 0 ${SVG_WIDTH} ${SVG_HEIGHT}`}
              className="lpc-chart-svg"
              role="img"
              aria-label={`${activeLoan.loan_id} repayment progress showing ${paidInstalments} of ${termMonths} confirmed instalments paid`}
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

              {recordedAreaD && <path d={recordedAreaD} fill={`url(#${gradId})`} />}
              {projectedLineD && (
                <path
                  d={projectedLineD}
                  className="lpc-line-remaining"
                  style={{ opacity: animDone ? 1 : 0 }}
                />
              )}
              {recordedLineD && <path d={recordedLineD} className="lpc-line-paid" />}

              {visibleHead && (
                <circle
                  cx={xFor(visibleHead.period).toFixed(1)}
                  cy={yFor(visibleHead.balance).toFixed(1)}
                  r="6.5"
                  className="lpc-marker"
                />
              )}
            </svg>
          ) : (
            <div className="lpc-empty-chart">Balance history is currently unavailable for this loan.</div>
          )}

          <div className="lpc-axis-labels">
            <span>Start</span>
            <span className="lpc-legend">
              <span className="lpc-legend-item">
                <span className="lpc-legend-swatch lpc-swatch-solid" aria-hidden="true" />
                Recorded balance
              </span>
              {projectedPoints.length > 0 && (
                <span className="lpc-legend-item">
                  <span className="lpc-legend-swatch lpc-swatch-dotted" aria-hidden="true" />
                  Projected balance
                </span>
              )}
            </span>
            <span>{termMonths} months</span>
          </div>
        </div>

        <div className="lpc-stats-col">
          <div className="lpc-balance-label">{balanceLabel}</div>
          <div className="lpc-balance-value">{shownBalance !== null ? formatWholeINR(shownBalance) : "Unavailable"}</div>

          <div
            className="lpc-progress-track"
            role="progressbar"
            aria-valuemin={0}
            aria-valuemax={termMonths}
            aria-valuenow={paidInstalments}
            aria-label="Confirmed instalments paid"
          >
            <div
              className="lpc-progress-fill"
              style={{
                width: `${shownProgressPct.toFixed(1)}%`,
                transition: animDone ? undefined : "none",
              }}
            />
          </div>
          <div className="lpc-instalments">
            {shownPaidInstalments} of {termMonths} instalments paid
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

          {isIncompleteRate && (
            <p className="lpc-disclaimer is-warning" role="note">
              A rate revision was recorded after instalment {lastVerifiedPeriod}, and its updated
              rate details are pending confirmation. Earlier verified balances are shown above.
            </p>
          )}
        </div>
      </div>
    </section>
  );
}
