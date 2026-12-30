/**
 * Safe persistence and root-attribute helpers for Employee Dashboard light/dark theme.
 * Defaults to light mode; only switches to dark when the user chooses dark.
 */

export const EMPLOYEE_THEME_STORAGE_KEY = "pitchcoders_employee_theme";

export function readStoredEmployeeTheme(storage) {
  try {
    const store = storage ?? (typeof window !== "undefined" ? window.localStorage : null);
    if (!store || typeof store.getItem !== "function") return "light";
    return store.getItem(EMPLOYEE_THEME_STORAGE_KEY) === "dark" ? "dark" : "light";
  } catch {
    return "light";
  }
}

export function persistEmployeeTheme(theme, storage) {
  const normalized = theme === "dark" ? "dark" : "light";
  try {
    const store = storage ?? (typeof window !== "undefined" ? window.localStorage : null);
    if (!store) return false;
    if (normalized === "light") {
      if (typeof store.removeItem === "function") store.removeItem(EMPLOYEE_THEME_STORAGE_KEY);
    } else if (typeof store.setItem === "function") {
      store.setItem(EMPLOYEE_THEME_STORAGE_KEY, normalized);
    }
    return true;
  } catch {
    return false;
  }
}

export function getNextEmployeeTheme(theme) {
  return theme === "dark" ? "light" : "dark";
}

export function getEmployeeThemeLabel(theme) {
  return theme === "dark" ? "Switch to light mode" : "Switch to dark mode";
}

export function applyEmployeeThemeAttribute(theme, rootElement) {
  const el = rootElement ?? (typeof document !== "undefined" ? document.documentElement : null);
  if (!el || typeof el.setAttribute !== "function") return;
  const resolved = theme === "dark" ? "dark" : "light";
  el.setAttribute("data-theme", resolved);
  if (el.style) {
    el.style.colorScheme = resolved;
  }
}
