import test from "node:test";
import assert from "node:assert/strict";
import { parseEmployeeToken, isTokenExpired } from "../utils/tokenAuth.js";
import { REQUEST_TYPE_LABELS, formatINR, getStatusVariant } from "../utils/formatters.js";

function makeFakeToken(payloadObj) {
  const b64 = Buffer.from(JSON.stringify(payloadObj))
    .toString("base64")
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
  return `${b64}.sig`;
}

test("parseEmployeeToken handles LSA and RM claims and rejects expired tokens", () => {
  const futureExp = Math.floor(Date.now() / 1000) + 3600;
  const lsa = parseEmployeeToken(makeFakeToken({ sub: "lsa-1", role: "loan_servicing_agent", exp: futureExp }));
  assert.equal(lsa.actorId, "lsa-1");
  assert.equal(lsa.role, "loan_servicing_agent");
  assert.equal(isTokenExpired(lsa), false);

  const expired = makeFakeToken({ sub: "rm-1", role: "relationship_manager", exp: Math.floor(Date.now() / 1000) - 5 });
  assert.throws(() => parseEmployeeToken(expired), /expired/i);
});

test("employee formatters cover all five servicing request types", () => {
  assert.equal(Object.keys(REQUEST_TYPE_LABELS).length, 5);
  assert.match(formatINR(100000), /1,00,000/);
  assert.equal(getStatusVariant("pending_rm_decision"), "info");
  assert.equal(getStatusVariant("approved"), "success");
  assert.equal(getStatusVariant("rejected"), "danger");
});
