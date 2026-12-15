import test from "node:test";
import assert from "node:assert/strict";
import { parseEmployeeToken, isTokenExpired } from "../utils/tokenAuth.js";
import { REQUEST_TYPE_LABELS, formatINR, getStatusVariant } from "../utils/formatters.js";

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

test("parseEmployeeToken parses valid 3-part LSA and RM backend JWTs", () => {
  const now = Math.floor(Date.now() / 1000);
  const lsa = parseEmployeeToken(
    makeJwtFixture({
      customer_id: null,
      env: "development",
      exp: now + 3600,
      iat: now,
      role: "loan_servicing_agent",
      sub: "lsa-1",
    })
  );
  assert.equal(lsa.actorId, "lsa-1");
  assert.equal(lsa.role, "loan_servicing_agent");
  assert.equal(isTokenExpired(lsa), false);

  const rm = parseEmployeeToken(
    `Bearer ${makeJwtFixture({
      customer_id: null,
      env: "development",
      exp: now + 3600,
      iat: now,
      role: "relationship_manager",
      sub: "rm-1",
    })}`
  );
  assert.equal(rm.actorId, "rm-1");
  assert.equal(rm.role, "relationship_manager");
});

test("parseEmployeeToken rejects malformed, missing-claim, expired, and non-employee tokens", () => {
  const now = Math.floor(Date.now() / 1000);

  // Reject 2-part tokens
  assert.throws(
    () => parseEmployeeToken(`${b64UrlJson({ sub: "lsa-1", role: "loan_servicing_agent", exp: now + 600 })}.sig`),
    /Invalid token format/i
  );

  // Empty / malformed
  assert.throws(() => parseEmployeeToken(""), /enter a signed employee/i);
  assert.throws(() => parseEmployeeToken("bad-token"), /Invalid token format/i);

  // Missing sub / exp
  assert.throws(
    () => parseEmployeeToken(makeJwtFixture({ role: "loan_servicing_agent", exp: now + 600 })),
    /sub/i
  );
  assert.throws(
    () => parseEmployeeToken(makeJwtFixture({ sub: "rm-1", role: "relationship_manager" })),
    /exp/i
  );

  // Expired
  assert.throws(
    () => parseEmployeeToken(makeJwtFixture({ sub: "rm-1", role: "relationship_manager", exp: now - 5 })),
    /expired/i
  );

  // Customer or unknown role rejected in employee workbench
  assert.throws(
    () => parseEmployeeToken(makeJwtFixture({ sub: "cust-1", role: "customer", customer_id: "CUST-001", exp: now + 600 })),
    /employee role/i
  );
  assert.throws(
    () => parseEmployeeToken(makeJwtFixture({ sub: "x-1", role: "admin", exp: now + 600 })),
    /employee role/i
  );
});

test("employee formatters cover all five servicing request types", () => {
  assert.equal(Object.keys(REQUEST_TYPE_LABELS).length, 5);
  assert.match(formatINR(100000), /1,00,000/);
  assert.equal(getStatusVariant("pending_rm_decision"), "info");
  assert.equal(getStatusVariant("approved"), "success");
  assert.equal(getStatusVariant("rejected"), "danger");
});
