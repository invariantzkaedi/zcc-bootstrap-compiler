// ZKAEDI AETHER v5.1.0 ("ATHANASIA II") — SPHRAGIS III Security, METRON III Budgets, DIAPHANEIA Provenance & CHRONOS III
import { DELEGATION_CERT, CRL_ENVELOPE } from "./sphragis_artifacts.js";

const _te = new TextEncoder();

export function canonicalJson(value) {
  if (value === null || typeof value !== "object") return JSON.stringify(value);
  if (Array.isArray(value)) return "[" + value.map((item) => canonicalJson(item === undefined ? null : item)).join(",") + "]";
  const keys = Object.keys(value).filter((k) => value[k] !== undefined).sort();
  return "{" + keys.map((k) => JSON.stringify(k) + ":" + canonicalJson(value[k])).join(",") + "}";
}

export function bytesToHex(bytes) {
  let out = "";
  for (let i = 0; i < bytes.length; i++) out += bytes[i].toString(16).padStart(2, "0");
  return out;
}

export function hexToBytes(hex) {
  if (typeof hex !== "string" || hex.length % 2 !== 0 || !/^[0-9a-fA-F]*$/.test(hex)) {
    throw new Error("Invalid hex string");
  }
  const out = new Uint8Array(hex.length / 2);
  for (let i = 0; i < out.length; i++) out[i] = parseInt(hex.slice(i * 2, i * 2 + 2), 16);
  return out;
}

export function bytesToB64Url(bytes) {
  let s = "";
  for (let i = 0; i < bytes.length; i++) s += String.fromCharCode(bytes[i]);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
}

export function b64UrlToBytes(b64u) {
  if (typeof b64u !== "string") throw new Error("Expected base64url string");
  const padLen = (4 - (b64u.length % 4)) % 4;
  const b64 = b64u.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat(padLen);
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

export async function sha256HexBytes(bytes) {
  const view = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  return bytesToHex(new Uint8Array(await crypto.subtle.digest("SHA-256", view)));
}

export async function sha256HexString(str) {
  return sha256HexBytes(_te.encode(String(str)));
}

export function constantTimeEqual(a, b) {
  const sa = String(a ?? "");
  const sb = String(b ?? "");
  const maxLen = Math.max(sa.length, sb.length);
  let diff = sa.length ^ sb.length;
  for (let i = 0; i < maxLen; i++) {
    const ca = i < sa.length ? sa.charCodeAt(i) : 0;
    const cb = i < sb.length ? sb.charCodeAt(i) : 0;
    diff |= ca ^ cb;
  }
  return diff === 0;
}

const PREDECESSOR_KEYS = [
  {
    key_id: "a4ddebf34271adc2233ade9fa43c94e5",
    version: "3.0.0",
    status: "retired_predecessor",
    jwk: {
      kty: "EC",
      crv: "P-256",
      x: "oNx5mdmcsyUH5yiGr2nvB65N18Bh2Jenvf8asvPZGPQ",
      y: "fZR_UjelQrmI3W13_Jvd4MTZVr-2LxY9Tfy3AM9pYgU",
      ext: true,
      key_ops: ["verify"],
    },
  },
];

let _ephemeralCtxPromise = null;

async function computeKeyId(pubJwk) {
  return (await sha256HexString(canonicalJson({ crv: pubJwk.crv, kty: pubJwk.kty, x: pubJwk.x, y: pubJwk.y }))).slice(0, 32);
}

export async function getSigningContextV5(env = {}) {
  let ring = {
    trust_root_version: 2,
    crl_version: 1,
    crl_issued_at_utc: null,
    crl_expires_at_utc: null,
    crl_expires_at_ms: null,
    revoked_key_ids: [],
    previous_keys: [],
    archived_keys: [],
    key_not_before_ms: null,
    key_expires_at_ms: null,
    delegated_key_id: null,
    delegation_cert: null,
    crl_envelope: null,
    external_root_anchor_sha256: null,
  };
  if (env.AETHER_KEY_RING_JSON) {
    try {
      const parsed = JSON.parse(env.AETHER_KEY_RING_JSON);
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        throw new Error("Keyring must be object");
      }
      ring = {
        trust_root_version: Number(parsed.trust_root_version ?? 2),
        crl_version: Number(parsed.crl_version ?? 1),
        crl_issued_at_utc: parsed.crl_issued_at_utc ?? null,
        crl_expires_at_utc: parsed.crl_expires_at_utc ?? null,
        crl_expires_at_ms: parsed.crl_expires_at_utc ? Date.parse(parsed.crl_expires_at_utc) : (parsed.crl_expires_at_ms ?? null),
        revoked_key_ids: Array.isArray(parsed.revoked_key_ids) ? parsed.revoked_key_ids : [],
        previous_keys: Array.isArray(parsed.previous_keys) ? parsed.previous_keys : [],
        archived_keys: Array.isArray(parsed.archived_keys) ? parsed.archived_keys : [],
        key_not_before_ms: parsed.key_not_before_ms ?? null,
        key_expires_at_ms: parsed.key_expires_at_ms ?? null,
        delegated_key_id: parsed.delegated_key_id ?? null,
        delegation_cert: parsed.delegation_cert ?? null,
        crl_envelope: parsed.crl_envelope ?? null,
        external_root_anchor_sha256: parsed.external_root_anchor_sha256 ?? null,
      };
    } catch {
      throw new Error("Corrupted AETHER_KEY_RING_JSON");
    }
  }

  if (env.AETHER_SIGNING_KEY_JWK) {
    const privJwk = JSON.parse(env.AETHER_SIGNING_KEY_JWK);
    const pubJwk = { kty: privJwk.kty, crv: privJwk.crv, x: privJwk.x, y: privJwk.y, ext: true, key_ops: ["verify"] };
    const keyId = await computeKeyId(pubJwk);
    if (ring.revoked_key_ids.includes(keyId)) throw new Error(`Active delegated key ${keyId} is revoked`);
    const nowMs = Date.now();
    if (ring.key_not_before_ms && nowMs < ring.key_not_before_ms) throw new Error(`Active delegated key ${keyId} not yet valid`);
    if (ring.key_expires_at_ms && nowMs > ring.key_expires_at_ms) throw new Error(`Active delegated key ${keyId} expired`);
    const privateKey = await crypto.subtle.importKey("jwk", privJwk, { name: "ECDSA", namedCurve: "P-256" }, false, ["sign"]);
    const publicKey = await crypto.subtle.importKey("jwk", pubJwk, { name: "ECDSA", namedCurve: "P-256" }, true, ["verify"]);
    return { keyId, publicJwk: pubJwk, privateKey, publicKey, trustMode: "delegated_pinned_es256", ring };
  }

  if (env.AETHER_REQUIRE_PINNED_KEYS === "1") {
    throw new Error("AETHER_SIGNING_KEY_JWK required when AETHER_REQUIRE_PINNED_KEYS=1");
  }

  if (!_ephemeralCtxPromise) {
    _ephemeralCtxPromise = (async () => {
      const kp = await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign", "verify"]);
      const fullPub = await crypto.subtle.exportKey("jwk", kp.publicKey);
      const pubJwk = { kty: fullPub.kty, crv: fullPub.crv, x: fullPub.x, y: fullPub.y, ext: true, key_ops: ["verify"] };
      const keyId = await computeKeyId(pubJwk);
      return { keyId, publicJwk: pubJwk, privateKey: kp.privateKey, publicKey: kp.publicKey, trustMode: "ephemeral_dev_es256", ring };
    })();
  }
  const base = await _ephemeralCtxPromise;
  return { ...base, ring };
}

export async function getTrustRootPayloadV5(env, deploymentMeta) {
  const ctx = await getSigningContextV5(env);
  const allKeys = [
    {
      key_id: ctx.keyId,
      role: "delegated_edge_compute",
      status: "active",
      trust_mode: ctx.trustMode,
      not_before_ms: ctx.ring.key_not_before_ms,
      expires_at_ms: ctx.ring.key_expires_at_ms,
      jwk: ctx.publicJwk,
    },
    ...ctx.ring.previous_keys,
    ...ctx.ring.archived_keys,
    ...PREDECESSOR_KEYS,
  ];
  const seenIds = new Set();
  for (const item of allKeys) {
    if (!item?.key_id || seenIds.has(item.key_id)) {
      throw new Error(`Duplicate or missing key_id in keyring: ${item?.key_id}`);
    }
    seenIds.add(item.key_id);
  }
  return {
    version: deploymentMeta.version || "5.1.0",
    scheme: "AETHER_SPHRAGIS_III_TRUST_ROOT",
    algorithm: "ECDSA_P256_SHA256",
    trust_root_version: ctx.ring.trust_root_version,
    crl_version: ctx.ring.crl_version,
    crl_issued_at_utc: ctx.ring.crl_issued_at_utc,
    crl_expires_at_utc: ctx.ring.crl_expires_at_utc,
    external_root_anchor_sha256: ctx.ring.external_root_anchor_sha256,
    delegated_key_role: "delegated_edge_compute",
    active_key_id: ctx.keyId,
    previous_key_ids: ctx.ring.previous_keys.map((k) => k.key_id),
    trust_mode: ctx.trustMode,
    revoked_key_ids: ctx.ring.revoked_key_ids,
    delegation_cert: ctx.ring.delegation_cert || DELEGATION_CERT,
    crl_envelope: ctx.ring.crl_envelope || CRL_ENVELOPE,
    genealogy: {
      v3_manifest_sha256: deploymentMeta.v3_predecessor_manifest_sha256,
      v4_manifest_sha256: deploymentMeta.predecessor_manifest_sha256,
      v501_manifest_sha256: deploymentMeta.v501_predecessor_manifest_sha256,
      v5_inner_manifest_sha256: deploymentMeta.deployment_manifest_sha256,
      v5_outer_manifest_sha256: deploymentMeta.outer_deployment_manifest_sha256,
    },
    deployment_manifest_sha256: deploymentMeta.deployment_manifest_sha256,
    outer_deployment_manifest_sha256: deploymentMeta.outer_deployment_manifest_sha256,
    predecessor_manifest_sha256: deploymentMeta.v501_predecessor_manifest_sha256 || deploymentMeta.predecessor_manifest_sha256,
    wasm_scalar_sha256: deploymentMeta.wasm_scalar_sha256,
    wasm_simd128_sha256: deploymentMeta.wasm_simd128_sha256,
    trusted_keys: allKeys,
  };
}

export async function getRevocationsPayloadV5(env = {}) {
  const ctx = await getSigningContextV5(env);
  return {
    scheme: "AETHER_CHRONOS_III_REVOCATION_LIST",
    trust_root_version: ctx.ring.trust_root_version,
    crl_version: ctx.ring.crl_version,
    crl_issued_at_utc: ctx.ring.crl_issued_at_utc,
    crl_expires_at_utc: ctx.ring.crl_expires_at_utc,
    revoked_key_ids: ctx.ring.revoked_key_ids,
    external_root_anchor_sha256: ctx.ring.external_root_anchor_sha256,
    crl_envelope: ctx.ring.crl_envelope || CRL_ENVELOPE,
  };
}

export async function signReceiptV5(ctx, bodyFields) {
  const unsigned = {
    receipt_version: "5.1.0",
    algorithm: "ECDSA_P256_SHA256",
    key_id: ctx.keyId,
    trust_mode: ctx.trustMode,
    trust_root_version: ctx.ring?.trust_root_version ?? 2,
    issued_at_ms: Date.now(),
    ...bodyFields,
  };
  const canon = canonicalJson(unsigned);
  const receiptSha256 = await sha256HexString(canon);
  const sigBuf = await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, ctx.privateKey, _te.encode(canon));
  const sigBytes = new Uint8Array(sigBuf);
  return {
    ...unsigned,
    receipt_sha256: receiptSha256,
    signature_b64u: bytesToB64Url(sigBytes),
    signature_hex: bytesToHex(sigBytes),
  };
}

export async function verifyReceiptV5(receipt, trustRootOrCtx, expectedBindings = {}) {
  const errors = [];
  if (!receipt || typeof receipt !== "object") return { valid: false, errors: ["Receipt object required"] };
  const { signature_b64u, signature_hex, receipt_sha256, ...unsigned } = receipt;

  if (unsigned.algorithm !== "ECDSA_P256_SHA256") {
    errors.push(`Algorithm confusion rejected: ${unsigned.algorithm}`);
  }

  const nowMs = Number(expectedBindings.now_ms || Date.now());
  const minTrustRootVersion = Number(expectedBindings.min_trust_root_version || 0);
  if (minTrustRootVersion > 0 && Number(trustRootOrCtx?.trust_root_version || 0) < minTrustRootVersion) {
    errors.push(`Trust root version rollback rejected: ${trustRootOrCtx?.trust_root_version} < ${minTrustRootVersion}`);
  }
  if (trustRootOrCtx?.crl_expires_at_utc && nowMs > Date.parse(trustRootOrCtx.crl_expires_at_utc)) {
    errors.push("CHRONOS III CRL expired");
  }

  const revoked = new Set(trustRootOrCtx?.revoked_key_ids || trustRootOrCtx?.ring?.revoked_key_ids || []);
  if (revoked.has(unsigned.key_id)) errors.push(`Key ${unsigned.key_id} is revoked`);

  let verifyKey = null;
  if (trustRootOrCtx?.trusted_keys) {
    const matches = trustRootOrCtx.trusted_keys.filter((k) => k.key_id === unsigned.key_id);
    if (matches.length > 1) {
      errors.push(`Duplicate key_id rejected: ${unsigned.key_id}`);
    } else if (matches.length === 0) {
      errors.push(`Unknown key_id: ${unsigned.key_id}`);
    } else {
      const matched = matches[0];
      const allowGrace = expectedBindings.allow_grace_keys !== false;
      const validStatus = matched.status === "active" || (allowGrace && matched.status === "grace_verify_only");
      if (!validStatus) errors.push(`Key ${unsigned.key_id} status=${matched.status} is not allowed`);
      else if (matched.not_before_ms && nowMs < matched.not_before_ms) errors.push(`Key ${unsigned.key_id} not valid yet`);
      else if (matched.expires_at_ms && nowMs > matched.expires_at_ms) errors.push(`Key ${unsigned.key_id} expired`);
      else verifyKey = await crypto.subtle.importKey("jwk", matched.jwk, { name: "ECDSA", namedCurve: "P-256" }, false, ["verify"]);
    }
  } else if (trustRootOrCtx?.publicKey && trustRootOrCtx?.keyId === unsigned.key_id) {
    verifyKey = trustRootOrCtx.publicKey;
  } else {
    errors.push(`Key ${unsigned.key_id} missing from verification trust root`);
  }

  if (expectedBindings.deployment_manifest_sha256 && unsigned.deployment_manifest_sha256 !== expectedBindings.deployment_manifest_sha256) {
    errors.push("deployment_manifest_sha256 mismatch");
  }
  if (expectedBindings.outer_deployment_manifest_sha256 && unsigned.outer_deployment_manifest_sha256 !== expectedBindings.outer_deployment_manifest_sha256) {
    errors.push("outer_deployment_manifest_sha256 mismatch");
  }

  const canon = canonicalJson(unsigned);
  const computedReceiptSha256 = await sha256HexString(canon);
  if (receipt_sha256 && computedReceiptSha256 !== receipt_sha256) errors.push("receipt_sha256 mismatch");

  let cryptoValid = false;
  if (verifyKey && (signature_b64u || signature_hex)) {
    try {
      const sigBytes = signature_b64u ? b64UrlToBytes(signature_b64u) : hexToBytes(signature_hex);
      cryptoValid = await crypto.subtle.verify({ name: "ECDSA", hash: "SHA-256" }, verifyKey, sigBytes, _te.encode(canon));
      if (!cryptoValid) errors.push("ECDSA P-256 signature returned false");
    } catch (e) {
      errors.push(`Signature verify error: ${e.message}`);
    }
  } else if (!signature_b64u && !signature_hex) {
    errors.push("Missing signature");
  }

  return { valid: errors.length === 0 && cryptoValid, crypto_valid: cryptoValid, computed_receipt_sha256: computedReceiptSha256, key_id: unsigned.key_id, errors };
}

export async function buildMerkleTree(receiptHexList) {
  if (!Array.isArray(receiptHexList) || receiptHexList.length === 0) throw new Error("Empty Merkle input");
  const leaves = [];
  for (const h of receiptHexList) leaves.push(await sha256HexString(`AETHER_V5_LEAF:${h}`));
  const levels = [leaves];
  while (levels[levels.length - 1].length > 1) {
    const cur = levels[levels.length - 1];
    const next = [];
    for (let i = 0; i < cur.length; i += 2) {
      const left = cur[i];
      const right = i + 1 < cur.length ? cur[i + 1] : cur[i];
      next.push(await sha256HexString(`AETHER_V5_NODE:${left}:${right}`));
    }
    levels.push(next);
  }
  const proofs = leaves.map((leafHash, idx) => {
    const steps = [];
    let pos = idx;
    for (let lvl = 0; lvl < levels.length - 1; lvl++) {
      const cur = levels[lvl];
      const isRight = (pos & 1) === 1;
      steps.push({ position: isRight ? "left" : "right", hash: cur[isRight ? pos - 1 : Math.min(pos + 1, cur.length - 1)] });
      pos >>= 1;
    }
    return { index: idx, receipt_sha256: receiptHexList[idx], leaf_hash: leafHash, steps };
  });
  return { merkle_root: levels[levels.length - 1][0], leaf_hashes: leaves, proofs };
}

export async function verifyMerkleProof(proof, expectedRoot) {
  if (!proof || typeof proof !== "object" || !proof.receipt_sha256 || !Array.isArray(proof.steps)) return false;
  let cur = await sha256HexString(`AETHER_V5_LEAF:${proof.receipt_sha256}`);
  if (proof.leaf_hash && cur !== proof.leaf_hash) return false;
  for (const step of proof.steps) {
    if (step.position === "left") cur = await sha256HexString(`AETHER_V5_NODE:${step.hash}:${cur}`);
    else if (step.position === "right") cur = await sha256HexString(`AETHER_V5_NODE:${cur}:${step.hash}`);
    else return false;
  }
  return cur === expectedRoot;
}

const _rateBuckets = new Map();
const _RATE_WINDOW_MS = 60000;

export function checkResourceBudgetV5(costEstimate, requestedBudget, env) {
  const srvOps = Math.max(1000, Number(env.AETHER_DEFAULT_MAX_OPS || 5000000));
  const srvWork = Math.max(4096, Number(env.AETHER_DEFAULT_MAX_WORKING_SET_BYTES || 131072));
  const srvLin = Math.max(262144, Number(env.AETHER_DEFAULT_MAX_LINEAR_MEMORY_BYTES || 262144));

  const reqOps = requestedBudget?.max_ops !== undefined ? Number(requestedBudget.max_ops) : srvOps;
  const reqWork = requestedBudget?.max_working_set_bytes !== undefined ? Number(requestedBudget.max_working_set_bytes) : srvWork;
  const reqLinRaw =
    requestedBudget?.max_wasm_linear_memory_bytes !== undefined
      ? Number(requestedBudget.max_wasm_linear_memory_bytes)
      : requestedBudget?.max_memory_bytes !== undefined
      ? Number(requestedBudget.max_memory_bytes)
      : srvLin;

  if (![reqOps, reqWork, reqLinRaw].every((v) => Number.isFinite(v) && v > 0)) {
    return { ok: false, status: 400, error: "Invalid METRON II resource budget parameters" };
  }

  const maxOps = Math.min(srvOps, reqOps);
  const maxWork = Math.min(srvWork, reqWork);
  const maxLin = Math.min(srvLin, reqLinRaw);

  const report = {
    estimated_ops: costEstimate.total_ops,
    max_ops: maxOps,
    estimated_working_set_bytes: costEstimate.working_set_bytes,
    max_working_set_bytes: maxWork,
    wasm_linear_memory_bytes: costEstimate.wasm_linear_memory_bytes,
    max_wasm_linear_memory_bytes: maxLin,
    host_overhead_bytes: costEstimate.host_overhead_bytes || 16384,
  };

  if (costEstimate.total_ops > maxOps) {
    return { ok: false, status: 422, error: `METRON II op budget exceeded: ${costEstimate.total_ops} > max_ops ${maxOps}`, budget_check: report };
  }
  if (costEstimate.working_set_bytes > maxWork) {
    return { ok: false, status: 422, error: `METRON II working-set budget exceeded: ${costEstimate.working_set_bytes} > max_working_set_bytes ${maxWork}`, budget_check: report };
  }
  if (costEstimate.wasm_linear_memory_bytes > maxLin) {
    return { ok: false, status: 422, error: `METRON II linear memory exceeded: ${costEstimate.wasm_linear_memory_bytes} > max_wasm_linear_memory_bytes ${maxLin}`, budget_check: report };
  }
  return { ok: true, budget: report };
}

export async function enforceAuthRateAndBudgetV5(request, env, costEstimate, requestedBudget = null) {
  const clientIp = request.headers.get("cf-connecting-ip") || request.headers.get("x-forwarded-for") || "local-loopback";
  const providedKey = request.headers.get("x-aether-key") || (request.headers.get("authorization") || "").replace(/^Bearer\s+/i, "") || "";

  let authStatus = "anonymous_public";
  if (env.AETHER_API_KEY_HASHES) {
    let allowed = [];
    try { allowed = JSON.parse(env.AETHER_API_KEY_HASHES); }
    catch { allowed = String(env.AETHER_API_KEY_HASHES).split(",").map((s) => s.trim()).filter(Boolean); }
    if (Array.isArray(allowed) && allowed.length > 0) {
      if (!providedKey) return { ok: false, status: 401, error: "Missing API key" };
      const kh = await sha256HexString(providedKey);
      let ok = false;
      for (const h of allowed) if (constantTimeEqual(kh, h)) ok = true;
      if (!ok) return { ok: false, status: 403, error: "Invalid API key" };
      authStatus = `key_${kh.slice(0, 12)}`;
    }
  } else if (providedKey) {
    authStatus = `client_${(await sha256HexString(providedKey)).slice(0, 12)}`;
  }

  const hardRpm = Math.max(10, Number(env.AETHER_RATE_LIMIT_RPM || 240));
  const reqRpm = request.headers.get("x-aether-rate-bucket-limit");
  const effectiveRpm = reqRpm && Number.isInteger(Number(reqRpm)) && Number(reqRpm) > 0 && Number(reqRpm) <= hardRpm ? Number(reqRpm) : hardRpm;
  const bucketKey = `${clientIp}:${authStatus}:${effectiveRpm}`;
  const now = Date.now();
  let arr = (_rateBuckets.get(bucketKey) || []).filter((t) => now - t < _RATE_WINDOW_MS);
  if (arr.length >= effectiveRpm) {
    _rateBuckets.set(bucketKey, arr);
    return { ok: false, status: 429, retry_after_sec: 1, error: `Rate limit exceeded (${effectiveRpm} req/min)` };
  }
  arr.push(now);
  if (_rateBuckets.size > 512) _rateBuckets.clear();
  _rateBuckets.set(bucketKey, arr);

  const bud = checkResourceBudgetV5(costEstimate, requestedBudget, env);
  if (!bud.ok) return bud;
  return { ok: true, auth: authStatus, rate_remaining: Math.max(0, effectiveRpm - arr.length), budget: bud.budget };
}

// MNEMOSYNE v5 Cache + Memory Bytes Accounting
const _CACHE_MAX = 256;
const _cache = new Map();
const _telemetry = {
  hits: 0,
  misses: 0,
  evictions: 0,
  avoided_ops: 0,
  cached_memory_bytes: 0,
  executions: 0,
  dag_executions: 0,
};

export async function computeCacheKeyV5(payload) {
  return sha256HexString(canonicalJson({ cache_schema: "mnemosyne_v5", ...payload }));
}

export function mnemosyneLookupV5(key) {
  const entry = _cache.get(key);
  if (!entry) {
    _telemetry.misses += 1;
    return null;
  }
  _cache.delete(key);
  _cache.set(key, entry);
  _telemetry.hits += 1;
  _telemetry.avoided_ops += entry.ops || 0;
  return entry;
}

export function mnemosyneStoreV5(key, value) {
  const entryBytes = (value.out_hex ? value.out_hex.length : 0) + JSON.stringify(value.result || {}).length;
  const item = { ...value, stored_bytes: entryBytes };
  if (_cache.has(key)) {
    const old = _cache.get(key);
    _telemetry.cached_memory_bytes -= old.stored_bytes || 0;
    _cache.delete(key);
  } else if (_cache.size >= _CACHE_MAX) {
    const oldestKey = _cache.keys().next().value;
    const old = _cache.get(oldestKey);
    _telemetry.cached_memory_bytes -= old?.stored_bytes || 0;
    _cache.delete(oldestKey);
    _telemetry.evictions += 1;
  }
  _cache.set(key, item);
  _telemetry.cached_memory_bytes = Math.max(0, _telemetry.cached_memory_bytes + entryBytes);
}

export function recordExecutionTelemetryV5({ isDag = false } = {}) {
  _telemetry.executions += 1;
  if (isDag) _telemetry.dag_executions += 1;
}

export function getTelemetrySnapshotV5() {
  const total = _telemetry.hits + _telemetry.misses;
  return {
    ..._telemetry,
    cache_entries: _cache.size,
    cache_capacity: _CACHE_MAX,
    hit_rate: total > 0 ? Number((_telemetry.hits / total).toFixed(4)) : 0,
  };
}
