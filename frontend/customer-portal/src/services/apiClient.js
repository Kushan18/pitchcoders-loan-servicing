const API_BASE_URL = (import.meta?.env?.VITE_API_BASE_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(message, status, detail) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export async function apiRequest(path, { method = "GET", token = "", body = null, headers = {} } = {}) {
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 20000);

  const reqHeaders = {
    Accept: "application/json",
    ...headers,
  };
  if (token) {
    reqHeaders.Authorization = `Bearer ${token}`;
  }
  if (body !== null) {
    reqHeaders["Content-Type"] = "application/json";
  }

  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method,
      headers: reqHeaders,
      body: body !== null ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    });
  } catch (err) {
    clearTimeout(timeoutId);
    if (err.name === "AbortError") {
      throw new ApiError("Request timed out while contacting the loan servicing backend.", 504, null);
    }
    throw new ApiError(
      `Cannot connect to backend at ${API_BASE_URL}. Confirm FastAPI is running.`,
      0,
      null
    );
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

export const customerApi = {
  getOverview: (token, customerId) =>
    apiRequest(`/api/v1/customers/${encodeURIComponent(customerId)}/overview`, { token }),
  listRequests: (token) => apiRequest("/api/v1/requests", { token }),
  getRequestDetail: (token, requestId) =>
    apiRequest(`/api/v1/requests/${encodeURIComponent(requestId)}`, { token }),
  getNotifications: (token, requestId) =>
    apiRequest(`/api/v1/requests/${encodeURIComponent(requestId)}/notifications`, { token }),
  submitRequest: (token, payload, idempotencyKey) =>
    apiRequest("/api/v1/requests", {
      method: "POST",
      token,
      body: payload,
      headers: idempotencyKey ? { "Idempotency-Key": idempotencyKey } : {},
    }),
  submitClarification: (token, requestId, responsePayload, expectedVersion) =>
    apiRequest(`/api/v1/requests/${encodeURIComponent(requestId)}/clarify`, {
      method: "POST",
      token,
      body: {
        response: responsePayload,
        expected_version: expectedVersion,
      },
    }),
  getHealth: () => apiRequest("/api/v1/health"),
};
