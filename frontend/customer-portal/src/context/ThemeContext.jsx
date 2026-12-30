import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import {
  applyThemeAttribute,
  getNextToggleTheme,
  getSystemTheme,
  normalizeThemeMode,
  persistThemeMode,
  readStoredThemeMode,
  resolveEffectiveTheme,
} from "../utils/themeHelpers";

const ThemeContext = createContext(null);

export function ThemeProvider({ children }) {
  const [themeMode, setThemeModeState] = useState(() => readStoredThemeMode());
  const [systemTheme, setSystemTheme] = useState(() => getSystemTheme());

  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return undefined;
    }
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const sync = (event) => setSystemTheme(event.matches ? "dark" : "light");
    setSystemTheme(mq.matches ? "dark" : "light");

    if (typeof mq.addEventListener === "function") {
      mq.addEventListener("change", sync);
      return () => mq.removeEventListener("change", sync);
    }
    if (typeof mq.addListener === "function") {
      mq.addListener(sync);
      return () => mq.removeListener(sync);
    }
    return undefined;
  }, []);

  const effectiveTheme = useMemo(
    () => resolveEffectiveTheme(themeMode, systemTheme),
    [themeMode, systemTheme]
  );

  useEffect(() => {
    applyThemeAttribute(effectiveTheme);
  }, [effectiveTheme]);

  const setThemeMode = useCallback((nextMode) => {
    const normalized = normalizeThemeMode(nextMode);
    setThemeModeState(normalized);
    persistThemeMode(normalized);
  }, []);

  const toggleTheme = useCallback(() => {
    const next = getNextToggleTheme(effectiveTheme);
    setThemeMode(next);
  }, [effectiveTheme, setThemeMode]);

  const value = useMemo(
    () => ({
      themeMode,
      effectiveTheme,
      setThemeMode,
      toggleTheme,
    }),
    [themeMode, effectiveTheme, setThemeMode, toggleTheme]
  );

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme() {
  const ctx = useContext(ThemeContext);
  if (!ctx) {
    return {
      themeMode: "auto",
      effectiveTheme: getSystemTheme(),
      setThemeMode: () => {},
      toggleTheme: () => {},
    };
  }
  return ctx;
}
