export const OFFICIAL_REQUEST_TYPES = [
  {
    id: "payment_change",
    title: "Payment Change Explanation",
    question: "Why did my loan payment change?",
    description: "Inspect payment history fluctuations, deterministic EMI comparisons, and policy rules.",
  },
  {
    id: "payment_deferral",
    title: "Payment Deferral",
    question: "Can I defer my next payment?",
    description: "Evaluate deferral limits, consecutive deferral counts, and payment-history requirements.",
  },
  {
    id: "payment_date_change",
    title: "Payment Date Change",
    question: "Can I change my payment date?",
    description: "Check 6-month frequency rules, 15-day due-date gap, and advance request timing.",
  },
  {
    id: "loan_modification",
    title: "Loan Modification",
    question: "Am I eligible for a loan modification?",
    description: "Review loan age, on-time EMI count, DTI threshold, and recent payment extensions.",
  },
  {
    id: "documents_needed",
    title: "Document Requirements",
    question: "What documents do I need to submit?",
    description: "Inspect the policy checklist and view verified, pending, expired, or missing documents.",
  },
];

export function formatINR(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return "Unavailable";
  }
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 2,
  }).format(Number(value));
}

export function formatDateTime(value) {
  if (!value) return "—";
  const dt = new Date(value);
  if (Number.isNaN(dt.getTime())) return String(value);
  return dt.toLocaleString("en-IN", {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatDateOnly(value) {
  if (!value) return "—";
  const dt = new Date(value);
  if (Number.isNaN(dt.getTime())) return String(value);
  return dt.toLocaleDateString("en-IN", {
    year: "numeric",
    month: "short",
    day: "2-digit",
  });
}

export function formatRequestTypeLabel(requestType) {
  const match = OFFICIAL_REQUEST_TYPES.find((r) => r.id === requestType);
  return match ? match.title : String(requestType || "Unknown");
}

export function getStatusVariant(status) {
  switch (status) {
    case "approved":
    case "eligible":
    case "verified":
      return "success";
    case "awaiting_info":
    case "pending":
    case "under_investigation":
    case "cannot_determine":
    case "expired":
      return "warning";
    case "rejected":
    case "ineligible":
    case "missing":
      return "danger";
    case "awaiting_approval":
    case "submitted":
      return "info";
    default:
      return "neutral";
  }
}

export function formatStatusText(value) {
  if (!value) return "Unknown";
  return String(value)
    .replace(/_/g, " ")
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

const FINALIZED_STATUSES = new Set(["approved", "rejected", "resolved"]);

export function isFinalizedStatus(status) {
  return FINALIZED_STATUSES.has(status);
}

export function getCustomerCurrentStatusSummary(detail) {
  if (!detail) {
    return {
      variant: "info",
      label: "Pending Investigation",
      message: "Pending automated investigation and employee review.",
    };
  }
  const status = detail.status;
  if (status === "approved") {
    return {
      variant: "success",
      label: "Approved",
      message: "RM approval recorded.",
    };
  }
  if (status === "rejected") {
    return {
      variant: "danger",
      label: "Rejected",
      message: "RM rejection recorded.",
    };
  }
  if (status === "resolved") {
    return {
      variant: "success",
      label: "Resolved",
      message: "Final servicing resolution recorded.",
    };
  }
  if (status === "awaiting_info") {
    return {
      variant: "warning",
      label: "Awaiting Clarification",
      message: "Pending your clarification before employee review resumes.",
    };
  }
  if (status === "awaiting_approval" && detail.lsa_review_completed) {
    return {
      variant: "info",
      label: "Pending RM Decision",
      message: "Loan Servicing Agent review completed. Pending Relationship Manager final decision.",
    };
  }
  if (status === "awaiting_approval") {
    return {
      variant: "info",
      label: "Pending Employee Review",
      message: "Pending mandatory Loan Servicing Agent review and Relationship Manager final decision.",
    };
  }
  return {
    variant: "info",
    label: formatStatusText(status || "Pending"),
    message: "Pending automated investigation and employee review.",
  };
}
