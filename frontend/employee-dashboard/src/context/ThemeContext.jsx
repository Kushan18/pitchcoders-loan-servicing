import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import {
  applyEmployeeThemeAttribute,
  getNextEmployeeTheme,
  persistEmployeeTheme,
  readStoredEmployeeTheme,
} from "../utils/themeHelpers";

const ThemeContext = createContext(null);

export function ThemeProvider({ children }) {
  const [theme, setThemeState] = useState(() => readStoredEmployeeTheme());

  useEffect(() => {
    applyEmployeeThemeAttribute(theme);
  }, [theme]);

  const setTheme = useCallback((nextTheme) => {
    const normalized = nextTheme === "dark" ? "dark" : "light";
    setThemeState(normalized);
    persistEmployeeTheme(normalized);
  }, []);

  const toggleTheme = useCallback(() => {
    setThemeState((prev) => {
      const next = getNextEmployeeTheme(prev);
      persistEmployeeTheme(next);
      return next;
    });
  }, []);

  const value = useMemo(() => ({ theme, setTheme, toggleTheme }), [theme, setTheme, toggleTheme]);

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme() {
  const ctx = useContext(ThemeContext);
  if (!ctx) {
    return { theme: "light", setTheme: () => {}, toggleTheme: () => {} };
  }
  return ctx;
}
