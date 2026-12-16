import { useCallback, useEffect, useRef, useState } from "react";
import { employeeApi } from "../services/apiClient";

export function useEmployeeQueue(session, onUnauthorized) {
  const [queue, setQueue] = useState([]);
  const [allRequests, setAllRequests] = useState([]);
  const [health, setHealth] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  // Keep callback ref stable so parent re-renders never retrigger useEffect in a loop.
  const onUnauthorizedRef = useRef(onUnauthorized);
  onUnauthorizedRef.current = onUnauthorized;

  const activeAbortRef = useRef(null);
  const requestSeqRef = useRef(0);
  const activeTokenRef = useRef(session?.token || "");

  const clearQueueData = useCallback(() => {
    requestSeqRef.current += 1;
    if (activeAbortRef.current) {
      activeAbortRef.current.abort();
      activeAbortRef.current = null;
    }
    activeTokenRef.current = "";
    setQueue([]);
    setAllRequests([]);
    setHealth(null);
    setError("");
    setLoading(false);
  }, []);

  const refresh = useCallback(async () => {
    const token = session?.token;
    if (!token) {
      clearQueueData();
      return;
    }

    // Deduplicate concurrent refresh clicks while an identical-token request is already active.
    if (activeAbortRef.current && activeTokenRef.current === token) {
      return;
    }

    if (activeAbortRef.current) {
      activeAbortRef.current.abort();
      activeAbortRef.current = null;
    }

    if (activeTokenRef.current && activeTokenRef.current !== token) {
      setQueue([]);
      setAllRequests([]);
      setHealth(null);
    }
    activeTokenRef.current = token;

    const seq = ++requestSeqRef.current;
    const controller = new AbortController();
    activeAbortRef.current = controller;

    setLoading(true);
    setError("");
    try {
      const [queueRes, allRes, healthRes] = await Promise.all([
        employeeApi.getQueue(token, true, controller.signal),
        employeeApi.listAllRequests(token, controller.signal),
        employeeApi.getHealth(controller.signal).catch(() => null),
      ]);
      if (seq !== requestSeqRef.current) return;
      setQueue(Array.isArray(queueRes) ? queueRes : []);
      setAllRequests(Array.isArray(allRes) ? allRes : []);
      if (healthRes !== null) {
        setHealth(healthRes);
      }
    } catch (err) {
      if (err.name === "AbortError" || seq !== requestSeqRef.current) {
        return;
      }
      if (err.status === 401 && typeof onUnauthorizedRef.current === "function") {
        clearQueueData();
        onUnauthorizedRef.current(err.message);
        return;
      }
      // Preserve existing queue/allRequests state when a temporary refresh fails.
      setError(err.message || "Unable to load employee review queue.");
    } finally {
      if (activeAbortRef.current === controller) {
        activeAbortRef.current = null;
      }
      if (seq === requestSeqRef.current) {
        setLoading(false);
      }
    }
  }, [session?.token, clearQueueData]);

  useEffect(() => {
    refresh();
    return () => {
      if (activeAbortRef.current) {
        activeAbortRef.current.abort();
        activeAbortRef.current = null;
      }
    };
  }, [refresh]);

  return { queue, allRequests, health, loading, error, refresh, clearQueueData };
}
