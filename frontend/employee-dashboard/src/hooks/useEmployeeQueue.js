import { useCallback, useEffect, useState } from "react";
import { employeeApi } from "../services/apiClient";

export function useEmployeeQueue(session, onUnauthorized) {
  const [queue, setQueue] = useState([]);
  const [allRequests, setAllRequests] = useState([]);
  const [health, setHealth] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    if (!session?.token) return;
    setLoading(true);
    setError("");
    try {
      const [queueRes, allRes, healthRes] = await Promise.all([
        employeeApi.getQueue(session.token, true),
        employeeApi.listAllRequests(session.token),
        employeeApi.getHealth().catch(() => null),
      ]);
      setQueue(Array.isArray(queueRes) ? queueRes : []);
      setAllRequests(Array.isArray(allRes) ? allRes : []);
      setHealth(healthRes);
    } catch (err) {
      if (err.status === 401 && typeof onUnauthorized === "function") {
        onUnauthorized(err.message);
        return;
      }
      setError(err.message || "Unable to load employee review queue.");
    } finally {
      setLoading(false);
    }
  }, [session?.token, onUnauthorized]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  return { queue, allRequests, health, loading, error, refresh };
}
