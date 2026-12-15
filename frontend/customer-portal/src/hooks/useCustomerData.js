import { useCallback, useEffect, useState } from "react";
import { customerApi } from "../services/apiClient";

export function useCustomerData(session, onUnauthorized) {
  const [overview, setOverview] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    if (!session?.token || !session?.customerId) return;
    setLoading(true);
    setError("");
    try {
      const data = await customerApi.getOverview(session.token, session.customerId);
      setOverview(data);
    } catch (err) {
      if (err.status === 401 && typeof onUnauthorized === "function") {
        onUnauthorized(err.message);
        return;
      }
      setError(err.message || "Unable to load customer servicing overview.");
    } finally {
      setLoading(false);
    }
  }, [session?.token, session?.customerId, onUnauthorized]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  return {
    overview,
    loading,
    error,
    refresh,
  };
}
