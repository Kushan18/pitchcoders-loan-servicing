export const GENERIC_LOGIN_ERROR =
  "We couldn't sign you in. Check your username and password and try again.";

export const CUSTOMER_DEMO_ACCOUNTS = [
  { username: "cust001", label: "Customer with loan" },
  { username: "cust002", label: "Customer with loan" },
  { username: "cust028", label: "Customer, no linked loan" },
];

export function isDemoModeEnabled(env = import.meta?.env) {
  return String(env?.VITE_DEMO_MODE || "").toLowerCase() === "true";
}

export function isDevTokenEnabled(env = import.meta?.env) {
  return Boolean(env?.DEV) && String(env?.VITE_ENABLE_DEV_TOKEN || "").toLowerCase() === "true";
}

export function getLoginErrorMessage(err) {
  const status = err?.status;
  if (status === 423) {
    return err?.message || "Account temporarily locked due to repeated failed attempts. Try again later.";
  }
  if (status === 429) {
    return err?.message || "Too many sign-in attempts. Please wait a moment and try again.";
  }
  if (status === 0 || status === 504) {
    return err?.message || "Unable to reach the loan servicing backend. Please try again.";
  }
  return GENERIC_LOGIN_ERROR;
}

export function hasEligibleLoans(overview) {
  return Array.isArray(overview?.loans) && overview.loans.length > 0;
}
