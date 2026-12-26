import React, { useEffect, useMemo, useState } from "react";

const PRINCIPAL = 100000;
const MONTHLY_RATE = 0.1 / 12;
const TERM_MONTHS = 24;
const WIDTH = 560;
const TOP = 20;
const BOTTOM = 230;
const DURATION_MS = 7000;
const HOLD_MS = 1800;

function formatINRWhole(value) {
  return `₹${Math.round(value).toLocaleString("en-IN")}`;
}

/**
 * Illustrative animated loan-balance chart for the Customer Portal sign-in screen.
 * Uses strictly synthetic sample values (₹1,00,000 at 10% p.a. over 24 months) —
 * never queries or reflects any customer account data.
 */
export function LoanBalanceChart() {
  const { emi, balances, linePath, areaPath } = useMemo(() => {
    const pow = Math.pow(1 + MONTHLY_RATE, TERM_MONTHS);
    const calcEmi = (PRINCIPAL * MONTHLY_RATE * pow) / (pow - 1);
    const series = [PRINCIPAL];
    for (let i = 1; i <= TERM_MONTHS; i++) {
      series.push(Math.max(0, series[i - 1] * (1 + MONTHLY_RATE) - calcEmi));
    }
    const xPos = (i) => (i / TERM_MONTHS) * WIDTH;
    const yPos = (v) => TOP + (1 - v / PRINCIPAL) * (BOTTOM - TOP);
    const d = series
      .map((v, i) => `${i === 0 ? "M" : "L"}${xPos(i).toFixed(1)} ${yPos(v).toFixed(1)}`)
      .join(" ");
    return {
      emi: calcEmi,
      balances: series,
      linePath: d,
      areaPath: `${d} L${WIDTH} ${BOTTOM} L0 ${BOTTOM} Z`,
    };
  }, []);

  const [progress, setProgress] = useState(0.5);

  useEffect(() => {
    const reduced =
      typeof window !== "undefined" &&
      window.matchMedia &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduced) {
      setProgress(0.5);
      return undefined;
    }

    let rafId = 0;
    let start = null;
    const step = (ts) => {
      if (start === null) start = ts;
      const elapsed = (ts - start) % (DURATION_MS + HOLD_MS);
      const t = Math.min(1, elapsed / DURATION_MS);
      const eased = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
      setProgress(eased);
      rafId = window.requestAnimationFrame(step);
    };
    rafId = window.requestAnimationFrame(step);
    return () => window.cancelAnimationFrame(rafId);
  }, []);

  const f = progress * TERM_MONTHS;
  const idx = Math.min(TERM_MONTHS, Math.floor(f));
  const frac = f - idx;
  const currentBalance =
    idx >= TERM_MONTHS ? 0 : balances[idx] + (balances[idx + 1] - balances[idx]) * frac;
  const clipWidth = progress * WIDTH;
  const dotY = TOP + (1 - currentBalance / PRINCIPAL) * (BOTTOM - TOP);

  return (
    <div className="cp-login-chart" aria-hidden="true">
      <svg viewBox="0 0 560 260">
        <defs>
          <linearGradient id="cp-balance-fade" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#35c2b3" stopOpacity="0.35" />
            <stop offset="1" stopColor="#35c2b3" stopOpacity="0" />
          </linearGradient>
          <clipPath id="cp-balance-reveal">
            <rect x="0" y="-10" width={clipWidth} height="280" />
          </clipPath>
        </defs>
        <g className="cp-chart-grid">
          <line x1="0" y1="20" x2="560" y2="20" />
          <line x1="0" y1="90" x2="560" y2="90" />
          <line x1="0" y1="160" x2="560" y2="160" />
          <line x1="0" y1="230" x2="560" y2="230" />
        </g>
        <g className="cp-chart-ticks">
          <text x="0" y="250">Month 0</text>
          <text x="280" y="250" textAnchor="middle">12</text>
          <text x="560" y="250" textAnchor="end">24</text>
        </g>
        <g clipPath="url(#cp-balance-reveal)">
          <path d={areaPath} fill="url(#cp-balance-fade)" />
          <path d={linePath} className="cp-chart-line" />
        </g>
        <circle cx={clipWidth} cy={dotY} r="7" className="cp-chart-dot" />
      </svg>
      <div className="cp-chart-stats">
        <div className="cp-chart-stat">
          <b>{formatINRWhole(emi)}</b>
          <span>Monthly EMI</span>
        </div>
        <div className="cp-chart-stat">
          <b>{Math.round(f)} of {TERM_MONTHS}</b>
          <span>Month</span>
        </div>
        <div className="cp-chart-stat">
          <b>{formatINRWhole(currentBalance)}</b>
          <span>Balance left</span>
        </div>
      </div>
      <div className="cp-chart-note">
        Illustrative example only (₹1,00,000 · 10% p.a. · 24 months) — not customer account data.
      </div>
    </div>
  );
}
