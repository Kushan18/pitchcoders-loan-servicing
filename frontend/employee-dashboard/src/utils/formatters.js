export const REQUEST_TYPE_LABELS = {
  payment_change: "Payment Change Explanation",
  payment_deferral: "Payment Deferral",
  payment_date_change: "Payment Date Change",
  loan_modification: "Loan Modification",
  documents_needed: "Document Requirements",
};

export function formatRequestType(requestType) {
  return REQUEST_TYPE_LABELS[requestType] || String(requestType || "Unknown");
}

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

export function formatStatusText(value) {
  if (!value) return "Unknown";
  return String(value)
    .replace(/_/g, " ")
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

export function getStatusVariant(status) {
  switch (status) {
    case "approved":
    case "eligible":
    case "verified":
    case "lsa_completed":
    case "rm_approved":
      return "success";
    case "awaiting_info":
    case "pending":
    case "under_investigation":
    case "cannot_determine":
    case "pending_lsa_review":
    case "expired":
      return "warning";
    case "rejected":
    case "ineligible":
    case "missing":
    case "rm_rejected":
      return "danger";
    case "awaiting_approval":
    case "pending_rm_decision":
    case "submitted":
      return "info";
    default:
      return "neutral";
  }
}
