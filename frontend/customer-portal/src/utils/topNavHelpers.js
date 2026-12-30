/**
 * Pure helper functions for the Customer Portal Top Navigation bar.
 */

export const TOP_NAV_TABS = [
  { id: "overview", label: "Overview" },
  { id: "loans", label: "Loans and payments" },
  { id: "requests", label: "My requests" },
];

export function shouldShowBadge(count) {
  return typeof count === "number" && Number.isFinite(count) && count > 0;
}

export function getCustomerInitials(displayName, fallbackCustomerId = "") {
  const cleanName = String(displayName || "").trim();
  if (cleanName) {
    const parts = cleanName.split(/\s+/).filter(Boolean);
    if (parts.length >= 2) {
      return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
    }
    return parts[0].slice(0, 2).toUpperCase();
  }
  const cleanId = String(fallbackCustomerId || "").replace(/[^A-Za-z0-9]/g, "");
  return cleanId ? cleanId.slice(0, 2).toUpperCase() : "C";
}

export function resolveActiveNavKey(activePage) {
  if (!activePage) return "overview";
  if (activePage === "request-detail") return "requests";
  return activePage;
}
