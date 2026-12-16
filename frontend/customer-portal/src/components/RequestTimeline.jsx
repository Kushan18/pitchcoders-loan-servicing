import React from "react";

export function RequestTimeline({ request }) {
  if (!request) return null;
  const status = request.status;
  const reviewStage = request.review_stage || "not_started";
  const lsaDone = Boolean(request.lsa_review_completed);
  const isFinal = status === "approved" || status === "rejected" || status === "resolved";
  const awaitingInfo = status === "awaiting_info";

  const steps = [
    {
      key: "submitted",
      label: "Submitted",
      sub: "Intake validated",
      state: "done",
    },
    {
      key: "investigation",
      label: "AI Investigation",
      sub: awaitingInfo ? "Clarification needed" : "Account & Policy RAG",
      state: status === "submitted" ? "current" : "done",
    },
    {
      key: "lsa_review",
      label: "Servicing Review",
      sub: lsaDone ? "LSA completed" : awaitingInfo ? "Paused for customer" : "Pending LSA",
      state: lsaDone
        ? "done"
        : status === "awaiting_approval" && reviewStage === "pending_lsa_review"
          ? "current"
          : awaitingInfo
            ? "current"
            : "pending",
    },
    {
      key: "rm_decision",
      label: "Manager Decision",
      sub: isFinal
        ? status === "approved"
          ? "Approved"
          : status === "rejected"
            ? "Rejected"
            : "Resolved"
        : lsaDone
          ? "Pending RM decision"
          : "Awaiting LSA",
      state:
        status === "rejected"
          ? "rejected"
          : isFinal
            ? "done"
            : lsaDone && status === "awaiting_approval"
              ? "current"
              : "pending",
    },
  ];

  return (
    <div className="timeline" aria-label="Request progress timeline">
      {steps.map((step, idx) => (
        <div key={step.key} className={`timeline-step ${step.state}`}>
          <div className="timeline-dot">{step.state === "done" ? "✓" : step.state === "rejected" ? "✕" : idx + 1}</div>
          <div className="timeline-label">{step.label}</div>
          <div className="timeline-sub">{step.sub}</div>
        </div>
      ))}
    </div>
  );
}
