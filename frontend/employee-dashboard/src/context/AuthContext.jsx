import React, { createContext, useContext, useEffect, useState } from "react";
import { employeeApi } from "../services/apiClient";
import { isTokenExpired, parseEmployeeToken } from "../utils/tokenAuth";

const STORAGE_KEY = "pitchcoders_employee_auth_v1";
const ALLOWED_EMPLOYEE_ROLES = new Set(["loan_servicing_agent", "relationship_manager"]);
const AuthContext = createContext(null);

function loadInitialSession() {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (isTokenExpired(parsed)) {
      sessionStorage.removeItem(STORAGE_KEY);
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

export function AuthProvider({ children }) {
  const [session, setSession] = useState(loadInitialSession);

  useEffect(() => {
    if (!session) {
      sessionStorage.removeItem(STORAGE_KEY);
      return;
    }
    if (isTokenExpired(session)) {
      sessionStorage.removeItem(STORAGE_KEY);
      setSession(null);
      return;
    }
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(session));
  }, [session]);

  const loginWithToken = (rawToken) => {
    const parsed = parseEmployeeToken(rawToken);
    if (!ALLOWED_EMPLOYEE_ROLES.has(parsed.role)) {
      throw new Error(
        `This dashboard requires an employee role ('loan_servicing_agent' or 'relationship_manager'), got '${parsed.role || "unknown"}'.`
      );
    }
    setSession(parsed);
    return parsed;
  };

  const loginWithSession = (tokenResponse) => {
    if (!tokenResponse?.access_token) {
      throw new Error("Login response did not include an access token.");
    }
    const parsed = parseEmployeeToken(tokenResponse.access_token);
    if (!ALLOWED_EMPLOYEE_ROLES.has(parsed.role)) {
      throw new Error(
        `This dashboard requires an employee role ('loan_servicing_agent' or 'relationship_manager'), got '${parsed.role || "unknown"}'.`
      );
    }
    const enriched = {
      ...parsed,
      refreshToken: tokenResponse.refresh_token || null,
      displayName: tokenResponse.user?.display_name || parsed.actorId,
      username: tokenResponse.user?.username || parsed.actorId,
    };
    setSession(enriched);
    return enriched;
  };

  const logout = () => {
    const activeToken = session?.token;
    const activeRefresh = session?.refreshToken || null;
    if (activeToken) {
      employeeApi.logout(activeToken, activeRefresh).catch(() => {});
    }
    sessionStorage.removeItem(STORAGE_KEY);
    setSession(null);
  };

  return (
    <AuthContext.Provider value={{ session, loginWithToken, loginWithSession, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
