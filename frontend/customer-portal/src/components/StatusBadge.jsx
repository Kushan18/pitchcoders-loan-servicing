import React from "react";
import { formatStatusText, getStatusVariant } from "../utils/formatters";

export function StatusBadge({ status, label }) {
  const variant = getStatusVariant(status);
  return <span className={`badge badge-${variant}`}>{label || formatStatusText(status)}</span>;
}
