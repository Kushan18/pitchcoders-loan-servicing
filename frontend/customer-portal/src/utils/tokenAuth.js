/**
 * Decode payload metadata from an HMAC-signed Bearer token (`payload_b64.sig_b64`)
 * purely for client-side session UI display & expiry validation.
 * Signature verification always remains strictly enforced by the FastAPI server.
 */
export function parseBearerToken(rawToken) {
  const token = typeof rawToken === "string" ? rawToken.trim().replace(/^Bearer\s+/i, "") : "";
  if (!token) {
    throw new Error("Please enter a signed Bearer token.");
  }
  const parts = token.split(".");
  if (parts.length !== 2 || !parts[0] || !parts[1]) {
    throw new Error("Invalid token format. Expected a signed '<payload>.<signature>' token.");
  }
  let base64 = parts[0].replace(/-/g, "+").replace(/_/g, "/");
  while (base64.length % 4 !== 0) {
    base64 += "=";
  }
  let payload;
  try {
    const jsonStr = atob(base64);
    payload = JSON.parse(jsonStr);
  } catch {
    throw new Error("Could not decode token payload.");
  }
  if (!payload || typeof payload !== "object") {
    throw new Error("Token payload is malformed.");
  }
  if (typeof payload.exp === "number" && Math.floor(Date.now() / 1000) >= payload.exp) {
    throw new Error("This access token has expired. Generate a fresh token and sign in again.");
  }
  return {
    token,
    actorId: payload.sub || "",
    role: payload.role || "",
    customerId: payload.customer_id || "",
    exp: payload.exp || null,
  };
}

export function isTokenExpired(session) {
  if (!session || typeof session.exp !== "number") return false;
  return Math.floor(Date.now() / 1000) >= session.exp;
}
