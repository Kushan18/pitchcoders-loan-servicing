/**
 * Decode payload metadata from the backend's 3-part JWT (`header.payload.signature`)
 * purely for client-side session UI display & expiry/claim pre-checks.
 * Cryptographic HMAC-SHA256 verification always remains strictly enforced by FastAPI.
 */
function decodeBase64UrlJson(segment, label) {
  if (!/^[A-Za-z0-9_-]+$/.test(segment)) {
    throw new Error(`Token ${label} contains invalid base64url characters.`);
  }
  let base64 = segment.replace(/-/g, "+").replace(/_/g, "/");
  while (base64.length % 4 !== 0) {
    base64 += "=";
  }
  let parsed;
  try {
    const binary = atob(base64);
    const bytes = Uint8Array.from(binary, (ch) => ch.charCodeAt(0));
    const jsonStr = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
    parsed = JSON.parse(jsonStr);
  } catch {
    throw new Error(`Could not decode token ${label}.`);
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new Error(`Token ${label} is malformed.`);
  }
  return parsed;
}

export function parseBearerToken(rawToken) {
  const token = typeof rawToken === "string" ? rawToken.trim().replace(/^Bearer\s+/i, "") : "";
  if (!token) {
    throw new Error("Please enter a signed Bearer token.");
  }
  const parts = token.split(".");
  if (parts.length !== 3 || !parts[0] || !parts[1] || !parts[2]) {
    throw new Error("Invalid token format. Expected a signed JWT ('<header>.<payload>.<signature>').");
  }

  const header = decodeBase64UrlJson(parts[0], "header");
  if (header.alg !== "HS256" || (header.typ && header.typ !== "JWT")) {
    throw new Error("Unsupported token header algorithm or type.");
  }

  const payload = decodeBase64UrlJson(parts[1], "payload");

  if (typeof payload.exp !== "number" || !Number.isFinite(payload.exp)) {
    throw new Error("Token missing numeric expiry ('exp') claim.");
  }
  if (Math.floor(Date.now() / 1000) >= payload.exp) {
    throw new Error("This access token has expired. Generate a fresh token and sign in again.");
  }

  const actorId = typeof payload.sub === "string" ? payload.sub.trim() : "";
  if (!actorId) {
    throw new Error("Token missing actor identity ('sub' claim).");
  }

  const role = typeof payload.role === "string" ? payload.role.trim() : "";
  if (role !== "customer") {
    throw new Error(
      `This portal requires a 'customer' role token (got '${role || "unknown"}').`
    );
  }

  const customerId = typeof payload.customer_id === "string" ? payload.customer_id.trim() : "";
  if (!customerId) {
    throw new Error("Customer token missing required 'customer_id' claim.");
  }

  return {
    token,
    actorId,
    role,
    customerId,
    exp: payload.exp,
    env: typeof payload.env === "string" ? payload.env : "development",
  };
}

export function isTokenExpired(session) {
  if (!session || typeof session.exp !== "number") return false;
  return Math.floor(Date.now() / 1000) >= session.exp;
}
