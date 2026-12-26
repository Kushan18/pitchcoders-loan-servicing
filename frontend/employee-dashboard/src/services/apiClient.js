const API_BASE_URL = (import.meta?.env?.VITE_API_BASE_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(message, status, detail) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export async function apiRequest(
  path,
  { method = "GET", token = "", body = null, signal = null, timeoutMs = 20000 } = {}
) {
  const controller = new AbortController();
  let timedOut = false;
  const timeoutId = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  const onExternalAbort = () => controller.abort();
  if (signal) {
    if (signal.aborted) {
      clearTimeout(timeoutId);
      const abortErr = new Error("Request aborted");
      abortErr.name = "AbortError";
      throw abortErr;
    }
    signal.addEventListener("abort", onExternalAbort, { once: true });
  }

  const headers = { Accept: "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== null) headers["Content-Type"] = "application/json";

  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method,
      headers,
      body: body !== null ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    });
  } catch (err) {
    clearTimeout(timeoutId);
    if (signal) signal.removeEventListener("abort", onExternalAbort);
    if (err.name === "AbortError") {
      if (timedOut) {
        throw new ApiError("Request timed out while contacting the backend.", 504, null);
      }
      throw err;
    }
    throw new ApiError(`Cannot connect to backend at ${API_BASE_URL}. Confirm FastAPI is running.`, 0, null);
  } finally {
    clearTimeout(timeoutId);
    if (signal) signal.removeEventListener("abort", onExternalAbort);
  }

  let data = null;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    data = await response.json().catch(() => null);
  } else {
    const text = await response.text().catch(() => "");
    data = text ? { detail: text } : null;
  }

  if (!response.ok) {
    const detail = data?.detail;
    const message =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((d) => d?.msg || JSON.stringify(d)).join("; ")
          : `Backend returned HTTP ${response.status}`;
    throw new ApiError(message, response.status, data);
  }

  return data;
}

export const employeeApi = {
  login: (username, password) =>
    apiRequest("/api/v1/auth/login", {
      method: "POST",
      body: { username, password },
    }),
  logout: (token, refreshToken = null) =>
    apiRequest("/api/v1/auth/logout", {
      method: "POST",
      token,
      body: refreshToken ? { refresh_token: refreshToken } : {},
    }),
  getQueue: (token, includeAwaitingInfo = true, signal = null) =>
    apiRequest(`/api/v1/employee/queue?include_awaiting_info=${includeAwaitingInfo}`, { token, signal }),
  listAllRequests: (token, signal = null) => apiRequest("/api/v1/requests", { token, signal }),
  getRequestDetail: (token, requestId, signal = null) =>
    apiRequest(`/api/v1/requests/${encodeURIComponent(requestId)}`, { token, signal }),
  getAuditHistory: (token, requestId, signal = null) =>
    apiRequest(`/api/v1/requests/${encodeURIComponent(requestId)}/audit`, { token, signal }),
  getCustomerOverview: (token, customerId, signal = null) =>
    apiRequest(`/api/v1/customers/${encodeURIComponent(customerId)}/overview`, { token, signal }),
  listDocuments: (token, params = {}, signal = null) => {
    const qs = new URLSearchParams();
    if (params.customer_id) qs.set("customer_id", params.customer_id);
    if (params.request_id) qs.set("request_id", params.request_id);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiRequest(`/api/v1/documents${suffix}`, { token, signal });
  },
  verifyDocument: (token, documentId, payload) =>
    apiRequest(`/api/v1/documents/${encodeURIComponent(documentId)}/verify`, {
      method: "POST",
      token,
      body: payload,
    }),
  downloadDocumentBlob: async (token, documentId) => {
    const resp = await fetch(`${API_BASE_URL}/api/v1/documents/${encodeURIComponent(documentId)}/download`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!resp.ok) {
      throw new ApiError(`Failed to download document (HTTP ${resp.status})`, resp.status, null);
    }
    return resp.blob();
  },
  submitLsaReview: (token, requestId, payload) =>
    apiRequest(`/api/v1/requests/${encodeURIComponent(requestId)}/review`, {
      method: "POST",
      token,
      body: payload,
    }),
  submitRmDecision: (token, requestId, payload) =>
    apiRequest(`/api/v1/requests/${encodeURIComponent(requestId)}/decision`, {
      method: "POST",
      token,
      body: payload,
    }),
  getHealth: (signal = null) => apiRequest("/api/v1/health", { signal }),
};
