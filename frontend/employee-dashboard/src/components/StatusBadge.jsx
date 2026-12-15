import React from "react";
import { formatStatusText, getStatusVariant } from "../utils/formatters";

export function StatusBadge({ status, label }) {
  return <span className={`badge badge-${getStatusVariant(status)}`}>{label || formatStatusText(status)}</span>;
}
