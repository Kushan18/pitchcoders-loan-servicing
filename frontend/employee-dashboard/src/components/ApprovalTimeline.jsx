import React, { useEffect, useState } from "react";

const RM_STAGE_COPY = {
  locked: "Locked until the Loan Servicing Agent finishes. The server enforces this rule.",
  unlocked: "Illustrative step: unlocks after Stage 1 LSA review (enforced server-side).",
  done: "Illustrative step: decision recorded in the audit trail and shared with the customer.",
};

/**
 * Illustrative four-stage approval workflow timeline for the Employee login screen.
 * Does NOT display live status for any real customer request — backend RBAC and actual
 * request records remain the sole source of truth inside the authenticated workbench.
 */
export function ApprovalTimeline() {
  const [phase, setPhase] = useState(0);

  useEffect(() => {
    const prefersReduced =
      typeof window !== "undefined" &&
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    if (prefersReduced) {
      setPhase(4);
      return undefined;
    }

    let timerId;
    let current = 0;

    const scheduleNext = () => {
      const delay = current === 4 ? 2600 : current === 3 ? 1900 : 1500;
      timerId = window.setTimeout(() => {
        current = (current + 1) % 5;
        setPhase(current);
        scheduleNext();
      }, delay);
    };

    scheduleNext();
    return () => {
      if (timerId !== undefined) window.clearTimeout(timerId);
    };
  }, []);

  const stepClass = (index, extra = "") => {
    const parts = ["emp-step"];
    if (extra) parts.push(extra);
    if (index < phase) parts.push("done");
    if (index === phase && phase < 4) parts.push("active");
    if (index === 3 && phase < 3) parts.push("locked");
    return parts.join(" ");
  };

  const rmNote = phase < 3 ? RM_STAGE_COPY.locked : phase === 3 ? RM_STAGE_COPY.unlocked : RM_STAGE_COPY.done;

  return (
    <div className="emp-timeline-wrap">
      <ol className="emp-timeline" aria-label="Illustrative four-stage approval workflow">
        <li className={stepClass(0)}>
          <span className="emp-node" aria-hidden="true">
            <svg className="emp-icon-main" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <path d="M3 11l2-6h10l2 6v5H3z" />
              <path d="M3 11h4l1 2h4l1-2h4" />
            </svg>
          </span>
          <div>
            <h3>Customer request received</h3>
            <p>A payment change, deferral, date change, loan modification or document query.</p>
          </div>
        </li>

        <li className={stepClass(1)}>
          <span className="emp-node" aria-hidden="true">
            <svg className="emp-icon-main" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <circle cx="9" cy="9" r="5" />
              <path d="M13 13l4 4" />
            </svg>
          </span>
          <div>
            <h3>System investigation</h3>
            <p>Account history, policy evidence and exact EMI calculations are gathered with sources.</p>
          </div>
        </li>

        <li className={stepClass(2)}>
          <span className="emp-node" aria-hidden="true">
            <svg className="emp-icon-main" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <rect x="4" y="3" width="12" height="14" rx="2" />
              <path d="M7.5 10l2 2 3.5-4" />
            </svg>
          </span>
          <div>
            <h3>
              Loan Servicing Agent review <span className="emp-badge">Stage 1</span>
            </h3>
            <p>Checks the evidence, then completes the review, asks for clarification or escalates.</p>
          </div>
        </li>

        <li className={stepClass(3, "emp-step-stage2")}>
          <span className="emp-node" aria-hidden="true">
            <svg className="emp-icon-main" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <path d="M10 2l6 2.5v4.5c0 4-2.6 7-6 8.5-3.4-1.5-6-4.5-6-8.5V4.5z" />
              <path d="M7.5 9.5l2 2 3.5-4" />
            </svg>
            <svg className="emp-icon-lock" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <rect x="4.5" y="9" width="11" height="8" rx="2" />
              <path d="M7 9V6.5a3 3 0 016 0V9" />
            </svg>
          </span>
          <div>
            <h3>
              Relationship Manager decision <span className="emp-badge">Stage 2</span>
            </h3>
            <p>{rmNote}</p>
          </div>
        </li>
      </ol>
      <p className="emp-timeline-note">
        Illustrative workflow guide only — live request stages and server-enforced approvals appear after sign-in.
      </p>
    </div>
  );
}
