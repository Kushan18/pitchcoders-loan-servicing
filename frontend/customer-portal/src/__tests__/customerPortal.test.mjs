import test from "node:test";
import assert from "node:assert/strict";
import { parseBearerToken, isTokenExpired } from "../utils/tokenAuth.js";
import { OFFICIAL_REQUEST_TYPES, formatINR, getStatusVariant } from "../utils/formatters.js";
import { apiRequest } from "../services/apiClient.js";

function b64UrlJson(obj) {
  return Buffer.from(JSON.stringify(obj))
    .toString("base64")
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
}

function makeJwtFixture(payloadObj, headerObj = { alg: "HS256", typ: "JWT" }) {
  return `${b64UrlJson(headerObj)}.${b64UrlJson(payloadObj)}.test_fixture_signature`;
}

test("parseBearerToken parses valid 3-part backend JWT format cleanly", () => {
  const now = Math.floor(Date.now() / 1000);
  const tok = makeJwtFixture({
    customer_id: "CUST-001",
    env: "development",
    exp: now + 3600,
    iat: now,
    role: "customer",
    sub: "cust-1",
  });
  const parsed = parseBearerToken(`Bearer ${tok}`);
  assert.equal(parsed.actorId, "cust-1");
  assert.equal(parsed.role, "customer");
  assert.equal(parsed.customerId, "CUST-001");
  assert.equal(parsed.env, "development");
  assert.equal(isTokenExpired(parsed), false);
});

test("parseBearerToken rejects expired, malformed, missing-claim, and non-customer tokens", () => {
  const now = Math.floor(Date.now() / 1000);

  // Old 2-part format must be rejected cleanly
  assert.throws(
    () => parseBearerToken(`${b64UrlJson({ sub: "cust-1", role: "customer", customer_id: "CUST-001", exp: now + 600 })}.sig`),
    /Invalid token format/i
  );

  // Empty / non-JWT input
  assert.throws(() => parseBearerToken(""), /enter a signed Bearer token/i);
  assert.throws(() => parseBearerToken("not-a-valid-token"), /Invalid token format/i);

  // Unsupported header alg
  assert.throws(
    () =>
      parseBearerToken(
        makeJwtFixture(
          { sub: "cust-1", role: "customer", customer_id: "CUST-001", exp: now + 600 },
          { alg: "none", typ: "JWT" }
        )
      ),
    /header algorithm/i
  );

  // Missing sub / exp / customer_id
  assert.throws(
    () => parseBearerToken(makeJwtFixture({ role: "customer", customer_id: "CUST-001", exp: now + 600 })),
    /sub/i
  );
  assert.throws(
    () => parseBearerToken(makeJwtFixture({ sub: "cust-1", role: "customer", customer_id: "CUST-001" })),
    /exp/i
  );
  assert.throws(
    () => parseBearerToken(makeJwtFixture({ sub: "cust-1", role: "customer", customer_id: null, exp: now + 600 })),
    /customer_id/i
  );

  // Expired token
  assert.throws(
    () => parseBearerToken(makeJwtFixture({ sub: "cust-1", role: "customer", customer_id: "CUST-001", exp: now - 60 })),
    /expired/i
  );

  // Incorrect role for customer portal
  assert.throws(
    () => parseBearerToken(makeJwtFixture({ sub: "lsa-1", role: "loan_servicing_agent", customer_id: null, exp: now + 600 })),
    /requires a 'customer' role/i
  );
});

test("official request types and formatters cover all five workflows", () => {
  assert.equal(OFFICIAL_REQUEST_TYPES.length, 5);
  assert.deepEqual(
    OFFICIAL_REQUEST_TYPES.map((r) => r.id),
    ["payment_change", "payment_deferral", "payment_date_change", "loan_modification", "documents_needed"]
  );
  assert.match(formatINR(8791.59), /8,791\.59/);
  assert.equal(formatINR(null), "Unavailable");
  assert.equal(getStatusVariant("approved"), "success");
  assert.equal(getStatusVariant("rejected"), "danger");
  assert.equal(getStatusVariant("awaiting_info"), "warning");
});

test("apiRequest propagates AbortError when aborted by caller rather than misreporting timeout", async () => {
  const controller = new AbortController();
  controller.abort();
  await assert.rejects(
    () => apiRequest("/api/v1/health", { signal: controller.signal }),
    (err) => err.name === "AbortError" && !/timed out/i.test(err.message)
  );
});
