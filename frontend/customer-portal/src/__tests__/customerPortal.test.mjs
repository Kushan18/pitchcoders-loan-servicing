import test from "node:test";
import assert from "node:assert/strict";
import { parseBearerToken, isTokenExpired } from "../utils/tokenAuth.js";
import { OFFICIAL_REQUEST_TYPES, formatINR, getStatusVariant } from "../utils/formatters.js";

function makeFakeUnsignedToken(payloadObj) {
  const b64 = Buffer.from(JSON.stringify(payloadObj))
    .toString("base64")
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
  return `${b64}.fakesig`;
}

test("parseBearerToken extracts customer metadata and rejects expired/empty tokens", () => {
  const futureExp = Math.floor(Date.now() / 1000) + 3600;
  const tok = makeFakeUnsignedToken({
    sub: "cust-1",
    role: "customer",
    customer_id: "CUST-001",
    exp: futureExp,
  });
  const parsed = parseBearerToken(`Bearer ${tok}`);
  assert.equal(parsed.actorId, "cust-1");
  assert.equal(parsed.role, "customer");
  assert.equal(parsed.customerId, "CUST-001");
  assert.equal(isTokenExpired(parsed), false);

  const expiredTok = makeFakeUnsignedToken({
    sub: "cust-1",
    role: "customer",
    customer_id: "CUST-001",
    exp: Math.floor(Date.now() / 1000) - 60,
  });
  assert.throws(() => parseBearerToken(expiredTok), /expired/i);
  assert.throws(() => parseBearerToken("not-a-valid-token"), /Invalid token format/i);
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
