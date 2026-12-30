/**
 * Pure helpers and safe storage utilities for Customer Portal light/dark theming.
 * Wraps every localStorage access in try/catch so restricted browsing contexts never throw.
 */

export const THEME_STORAGE_KEY = "pitchcoders_customer_theme";
export const THEME_MODES = ["auto", "light", "dark"];

export function normalizeThemeMode(value) {
  if (value === "light" || value === "dark" || value === "auto") {
    return value;
  }
  return "light";
}

export function readStoredThemeMode(storage) {
  try {
    const store = storage ?? (typeof window !== "undefined" ? window.localStorage : null);
    if (!store || typeof store.getItem !== "function") return "light";
    const raw = store.getItem(THEME_STORAGE_KEY);
    if (raw === "dark" || raw === "light" || raw === "auto") return raw;
    return "light";
  } catch {
    return "light";
  }
}

export function persistThemeMode(mode, storage) {
  const normalized = normalizeThemeMode(mode);
  try {
    const store = storage ?? (typeof window !== "undefined" ? window.localStorage : null);
    if (!store) return false;
    if (normalized === "light") {
      if (typeof store.removeItem === "function") store.removeItem(THEME_STORAGE_KEY);
    } else if (typeof store.setItem === "function") {
      store.setItem(THEME_STORAGE_KEY, normalized);
    }
    return true;
  } catch {
    return false;
  }
}

export function getSystemTheme() {
  try {
    if (typeof window !== "undefined" && typeof window.matchMedia === "function") {
      return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    }
  } catch {
    // ignore
  }
  return "light";
}

export function resolveEffectiveTheme(mode, systemTheme = getSystemTheme()) {
  if (mode === "light" || mode === "dark") return mode;
  return systemTheme === "dark" ? "dark" : "light";
}

export function getNextToggleTheme(effectiveTheme) {
  return effectiveTheme === "dark" ? "light" : "dark";
}

export function getThemeToggleLabel(effectiveTheme) {
  return effectiveTheme === "dark" ? "Switch to light mode" : "Switch to dark mode";
}

export function applyThemeAttribute(effectiveTheme, rootElement) {
  const el = rootElement ?? (typeof document !== "undefined" ? document.documentElement : null);
  if (!el || typeof el.setAttribute !== "function") return;
  const resolved = effectiveTheme === "dark" ? "dark" : "light";
  el.setAttribute("data-theme", resolved);
  if (el.style) {
    el.style.colorScheme = resolved;
  }
}
