const API_BASE_URL = (import.meta?.env?.VITE_API_BASE_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(message, status, detail) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export async function apiRequest(path, { method = "GET", token = "", body = null } = {}) {
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 20000);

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
    if (err.name === "AbortError") {
      throw new ApiError("Request timed out while contacting the backend.", 504, null);
    }
    throw new ApiError(`Cannot connect to backend at ${API_BASE_URL}. Confirm FastAPI is running.`, 0, null);
  } finally {
    clearTimeout(timeoutId);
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
  getQueue: (token, includeAwaitingInfo = true) =>
    apiRequest(`/api/v1/employee/queue?include_awaiting_info=${includeAwaitingInfo}`, { token }),
  listAllRequests: (token) => apiRequest("/api/v1/requests", { token }),
  getRequestDetail: (token, requestId) =>
    apiRequest(`/api/v1/requests/${encodeURIComponent(requestId)}`, { token }),
  getAuditHistory: (token, requestId) =>
    apiRequest(`/api/v1/requests/${encodeURIComponent(requestId)}/audit`, { token }),
  getCustomerOverview: (token, customerId) =>
    apiRequest(`/api/v1/customers/${encodeURIComponent(customerId)}/overview`, { token }),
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
  getHealth: () => apiRequest("/api/v1/health"),
};
