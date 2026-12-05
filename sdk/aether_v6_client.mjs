/**
 * ZKAEDI AETHER v6.0.0 ("AUTOKRATOR OMEGA") — SPHRAGIS IV & MNEMOSYNE IV JavaScript SDK.
 * Canonical JSON encoding, ZKAEDI_COMPUTE_RECEIPT_V6 verification, and trust-context caching.
 */
import crypto from "node:crypto";

export const RECEIPT_SCHEMA_V6 = "ZKAEDI_COMPUTE_RECEIPT_V6";
export const RECEIPT_DOMAIN_V6 = "zkaedi.compute.receipt.v6";

export function canonicalJson(val) {
  if (val === null || typeof val !== "object") {
    return JSON.stringify(val);
  }
  if (Array.isArray(val)) {
    return "[" + val.map((x) => canonicalJson(x)).join(",") + "]";
  }
  const keys = Object.keys(val).sort();
  return "{" + keys.map((k) => JSON.stringify(k) + ":" + canonicalJson(val[k])).join(",") + "}";
}

export function sha256HexBytes(buf) {
  return crypto.createHash("sha256").update(buf).digest("hex");
}

export function verifyEs256Jwk(pubJwk, messageBytes, sigB64u) {
  try {
    if (!pubJwk || pubJwk.kty !== "EC" || pubJwk.crv !== "P-256") return false;
    const keyObj = crypto.createPublicKey({ key: pubJwk, format: "jwk" });
    const sigBuf = Buffer.from(sigB64u, "base64url");
    if (sigBuf.length !== 64) return false;
    return crypto.verify("sha256", messageBytes, { key: keyObj, dsaEncoding: "ieee-p1363" }, sigBuf);
  } catch {
    return false;
  }
}

export class MnemosyneTrustCache {
  constructor(maxEntries = 64) {
    this.maxEntries = Math.max(1, maxEntries | 0);
    this.map = new Map();
    this.hits = 0;
    this.misses = 0;
  }

  _keyStr(k) {
    return `${k.trust_root_sha256}:${k.crl_sha256}:${k.execution_policy_sha256}:${k.expires_at}`;
  }

  invalidateForCrlChange(newCrlSha256) {
    let removed = 0;
    for (const [ks, rec] of this.map.entries()) {
      if (rec.crl_sha256 !== newCrlSha256) {
        this.map.delete(ks);
        removed += 1;
      }
    }
    return removed;
  }

  getOrVerify(keyObj, verifierFn, nowMs = Date.now()) {
    const expMs = Date.parse(keyObj.expires_at);
    const ks = this._keyStr(keyObj);
    if (!Number.isFinite(expMs) || expMs <= nowMs) {
      this.map.delete(ks);
      throw new Error("Trust context expired before use");
    }
    const existing = this.map.get(ks);
    if (existing) {
      this.hits += 1;
      return existing.result;
    }
    this.misses += 1;
    const result = verifierFn();
    if (!result || !result.valid) {
      throw new Error("Trust context failed verification; not cached");
    }
    if (this.map.size >= this.maxEntries) {
      const oldest = this.map.keys().next().value;
      this.map.delete(oldest);
    }
    this.map.set(ks, { crl_sha256: keyObj.crl_sha256, result });
    return result;
  }
}

export function verifyComputeReceiptV6(signedReceipt, opts) {
  const {
    keyringByKid = {},
    revokedKids = new Set(),
    expectedKernelSha256 = null,
    expectedInputObj = undefined,
    expectedOutputObj = undefined,
    expectedNonce = null,
    seenNonces = null,
    nowMs = Date.now(),
  } = opts || {};

  const errors = [];
  if (!signedReceipt || signedReceipt.schema !== "ZKAEDI_SPHRAGIS_IV_SIGNED_RECEIPT_V6") {
    return { valid: false, errors: ["Invalid signed receipt schema"] };
  }
  const payload = signedReceipt.payload;
  const sigs = signedReceipt.signatures;
  if (!payload || typeof payload !== "object" || !sigs || typeof sigs !== "object") {
    return { valid: false, errors: ["Missing payload or signatures"] };
  }
  if (payload.schema !== RECEIPT_SCHEMA_V6 || payload.domain !== RECEIPT_DOMAIN_V6) {
    errors.push("Schema or domain mismatch");
  }
  const kid = String(payload.signer_key_id || "");
  if (revokedKids.has(kid)) errors.push(`Signer key revoked: ${kid}`);
  const krec = keyringByKid[kid];
  if (!krec) {
    return { valid: false, errors: [...errors, `Unknown key_id: ${kid}`] };
  }
  if (krec.role === "root_custody") errors.push("Root custody key rejected at edge");
  if (!["ACTIVE", "GRACE"].includes(krec.status)) errors.push(`Invalid key status: ${krec.status}`);
  if (Date.parse(payload.issued_at) > nowMs + 30000) errors.push("Receipt issued_at in future");
  if (Date.parse(payload.expires_at) <= nowMs) errors.push("Receipt expired");
  if (krec.expires_at && Date.parse(krec.expires_at) <= nowMs) errors.push("Signer key expired");
  if (expectedKernelSha256 && payload.kernel_sha256 !== expectedKernelSha256) errors.push("kernel_sha256 mismatch");
  if (expectedInputObj !== undefined && payload.input_sha256 !== sha256HexBytes(Buffer.from(canonicalJson(expectedInputObj), "utf8"))) {
    errors.push("input_sha256 mismatch");
  }
  if (expectedOutputObj !== undefined && payload.output_sha256 !== sha256HexBytes(Buffer.from(canonicalJson(expectedOutputObj), "utf8"))) {
    errors.push("output_sha256 mismatch");
  }
  const nonce = String(payload.request_nonce || "");
  if (expectedNonce && nonce !== expectedNonce) errors.push("request_nonce mismatch");
  if (seenNonces && seenNonces.has(nonce)) errors.push("request_nonce replay rejected");

  const msgBuf = Buffer.from(canonicalJson(payload), "utf8");
  if (!verifyEs256Jwk(krec.es256_public_jwk, msgBuf, String(sigs.es256_sig_b64u || ""))) {
    errors.push("ES256 signature invalid");
  }
  const valid = errors.length === 0;
  if (valid && seenNonces) seenNonces.add(nonce);
  return { valid, evidence_type: payload.evidence_type, signer_key_id: kid, errors };
}
