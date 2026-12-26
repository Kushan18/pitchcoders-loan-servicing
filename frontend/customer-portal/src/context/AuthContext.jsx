import React, { createContext, useContext, useEffect, useState } from "react";
import { customerApi } from "../services/apiClient";
import { isTokenExpired, parseBearerToken } from "../utils/tokenAuth";

const STORAGE_KEY = "pitchcoders_customer_auth_v1";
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
    const parsed = parseBearerToken(rawToken);
    if (parsed.role !== "customer") {
      throw new Error(
        `This portal requires a 'customer' role token (got '${parsed.role || "unknown"}').`
      );
    }
    if (!parsed.customerId) {
      throw new Error("Customer token must include a customer_id claim.");
    }
    setSession(parsed);
    return parsed;
  };

  const loginWithSession = (tokenResponse) => {
    if (!tokenResponse?.access_token) {
      throw new Error("Login response did not include an access token.");
    }
    const parsed = parseBearerToken(tokenResponse.access_token);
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
      customerApi.logout(activeToken, activeRefresh).catch(() => {});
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
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
