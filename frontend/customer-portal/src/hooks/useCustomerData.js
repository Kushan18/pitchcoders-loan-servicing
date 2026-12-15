import { useCallback, useEffect, useRef, useState } from "react";
import { customerApi } from "../services/apiClient";

export function useCustomerData(session, onUnauthorized) {
  const [overview, setOverview] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const onUnauthorizedRef = useRef(onUnauthorized);
  onUnauthorizedRef.current = onUnauthorized;

  const activeAbortRef = useRef(null);
  const requestSeqRef = useRef(0);
  const lastCustomerRef = useRef(session?.customerId || "");

  const refresh = useCallback(async () => {
    const token = session?.token;
    const customerId = session?.customerId;

    if (activeAbortRef.current) {
      activeAbortRef.current.abort();
      activeAbortRef.current = null;
    }

    if (!token || !customerId) {
      lastCustomerRef.current = "";
      setOverview(null);
      setError("");
      setLoading(false);
      return;
    }

    if (lastCustomerRef.current && lastCustomerRef.current !== customerId) {
      setOverview(null);
    }
    lastCustomerRef.current = customerId;

    const seq = ++requestSeqRef.current;
    const controller = new AbortController();
    activeAbortRef.current = controller;

    setLoading(true);
    setError("");
    try {
      const data = await customerApi.getOverview(token, customerId, controller.signal);
      if (seq !== requestSeqRef.current) return;
      setOverview(data);
    } catch (err) {
      if (err.name === "AbortError" || seq !== requestSeqRef.current) {
        return;
      }
      if (err.status === 401 && typeof onUnauthorizedRef.current === "function") {
        setOverview(null);
        onUnauthorizedRef.current(err.message);
        return;
      }
      setError(err.message || "Unable to load customer servicing overview.");
    } finally {
      if (seq === requestSeqRef.current) {
        setLoading(false);
        if (activeAbortRef.current === controller) {
          activeAbortRef.current = null;
        }
      }
    }
  }, [session?.token, session?.customerId]);

  useEffect(() => {
    refresh();
    return () => {
      if (activeAbortRef.current) {
        activeAbortRef.current.abort();
        activeAbortRef.current = null;
      }
    };
  }, [refresh]);

  const clearCustomerData = useCallback(() => {
    requestSeqRef.current += 1;
    if (activeAbortRef.current) {
      activeAbortRef.current.abort();
      activeAbortRef.current = null;
    }
    lastCustomerRef.current = "";
    setOverview(null);
    setError("");
    setLoading(false);
  }, []);

  return {
    overview,
    loading,
    error,
    refresh,
    clearCustomerData,
  };
}
