// ZKAEDI AETHER v5.1.0 ("ATHANASIA II") — Strict External-Anchor JS SDK (SPHRAGIS III + CHRONOS III)

const _te = new TextEncoder();

function _getCrypto() {
  if (typeof globalThis !== "undefined" && globalThis.crypto && globalThis.crypto.subtle) return globalThis.crypto;
  throw new Error("Web Crypto API (crypto.subtle) required");
}

export function canonicalJson(value) {
  if (value === null || typeof value !== "object") return JSON.stringify(value);
  if (Array.isArray(value)) return "[" + value.map((item) => canonicalJson(item)).join(",") + "]";
  const keys = Object.keys(value).filter((k) => value[k] !== undefined).sort();
  return "{" + keys.map((k) => JSON.stringify(k) + ":" + canonicalJson(value[k])).join(",") + "}";
}

export function b64UrlToBytes(b64u) {
  if (typeof b64u !== "string") throw new Error("Expected base64url string");
  const pad = (4 - (b64u.length % 4)) % 4;
  const bin = atob(b64u.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat(pad));
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

export async function sha256HexString(s) {
  const d = await _getCrypto().subtle.digest("SHA-256", _te.encode(String(s)));
  return Array.from(new Uint8Array(d), (b) => b.toString(16).padStart(2, "0")).join("");
}

export async function verifyMerkleProofOffline(proof, expectedRoot) {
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

export async function verifyReceiptOffline(receipt, trustRoot, opts = {}) {
  const errors = [];
  if (!receipt || typeof receipt !== "object") return { valid: false, errors: ["Receipt object required"] };
  if (!trustRoot || !Array.isArray(trustRoot.trusted_keys)) {
    return { valid: false, errors: ["SPHRAGIS III fail-closed: explicit external trustRoot with trusted_keys required"] };
  }
  if (trustRoot.algorithm && trustRoot.algorithm !== "ECDSA_P256_SHA256") {
    errors.push(`TrustRoot algorithm confusion rejected: ${trustRoot.algorithm}`);
  }
  const nowMs = opts.nowMs ?? Date.now();
  const minTrVer = Number(opts.minTrustRootVersion || 0);
  if (minTrVer > 0 && Number(trustRoot.trust_root_version || 0) < minTrVer) {
    errors.push(`CHRONOS III trust_root_version rollback rejected: ${trustRoot.trust_root_version} < ${minTrVer}`);
  }
  if (trustRoot.crl_expires_at_utc && nowMs > Date.parse(trustRoot.crl_expires_at_utc)) {
    errors.push(`CHRONOS III CRL expired at ${trustRoot.crl_expires_at_utc}`);
  }

  const { signature_b64u, signature_hex, receipt_sha256, ...unsigned } = receipt;
  if (unsigned.algorithm !== "ECDSA_P256_SHA256") {
    errors.push(`Receipt algorithm confusion rejected: ${unsigned.algorithm}`);
  }

  const revoked = new Set([
    ...(trustRoot.revoked_key_ids || []),
    ...(trustRoot.crl_envelope?.payload?.revoked_key_ids || []),
  ]);
  if (revoked.has(unsigned.key_id)) errors.push(`Key ${unsigned.key_id} is revoked`);

  const seenIds = new Set();
  for (const k of trustRoot.trusted_keys) {
    if (!k?.key_id || seenIds.has(k.key_id)) errors.push(`Duplicate or missing key_id in keyring: ${k?.key_id}`);
    else seenIds.add(k.key_id);
  }

  const matches = trustRoot.trusted_keys.filter((k) => k.key_id === unsigned.key_id);
  const keyEntry = matches.length === 1 ? matches[0] : null;
  const allowGrace = opts.allowGraceKeys !== false;
  if (matches.length > 1) errors.push(`Duplicate key_id rejected: ${unsigned.key_id}`);
  else if (!keyEntry) errors.push(`Key ${unsigned.key_id} not in pinned trustRoot`);
  else if (!(keyEntry.status === "active" || (allowGrace && keyEntry.status === "grace_verify_only"))) {
    errors.push(`Key ${unsigned.key_id} status=${keyEntry.status} disallowed`);
  } else if (keyEntry.not_before_ms && nowMs < keyEntry.not_before_ms) {
    errors.push(`Key ${unsigned.key_id} not valid yet`);
  } else if (keyEntry.expires_at_ms && nowMs > keyEntry.expires_at_ms) {
    errors.push(`Key ${unsigned.key_id} expired`);
  }

  const innerPin = trustRoot.deployment_manifest_sha256;
  if (opts.requirePinnedManifest !== false && innerPin && innerPin !== "bootstrap-unqualified" && unsigned.deployment_manifest_sha256 !== innerPin) {
    errors.push("deployment_manifest_sha256 mismatch against pinned trustRoot");
  }
  const outerPin = trustRoot.outer_deployment_manifest_sha256;
  const outerGot = unsigned.outer_deployment_manifest_sha256;
  if (opts.requirePinnedManifest !== false && outerPin && outerPin !== "bootstrap-unqualified" && outerGot !== outerPin && outerGot !== "authenticated-via-outer-manifest") {
    errors.push("outer_deployment_manifest_sha256 mismatch against pinned trustRoot");
  }
  if (opts.checkWasmBinding !== false && unsigned.wasm_module_sha256) {
    const mode = unsigned.execution_mode;
    const expectedWasm = mode === "simd128" ? trustRoot.wasm_simd128_sha256 : trustRoot.wasm_scalar_sha256;
    if (expectedWasm && expectedWasm !== "bootstrap-unqualified" && unsigned.wasm_module_sha256 !== expectedWasm) {
      errors.push(`wasm_module_sha256 mismatch for mode=${mode}`);
    }
  }

  const canon = canonicalJson(unsigned);
  const calcSha = await sha256HexString(canon);
  if (receipt_sha256 && calcSha !== receipt_sha256) errors.push("receipt_sha256 mismatch");

  let cryptoValid = false;
  if (keyEntry && signature_b64u && errors.length === 0) {
    try {
      const c = _getCrypto();
      const pubKey = await c.subtle.importKey("jwk", keyEntry.jwk, { name: "ECDSA", namedCurve: "P-256" }, false, ["verify"]);
      cryptoValid = await c.subtle.verify({ name: "ECDSA", hash: "SHA-256" }, pubKey, b64UrlToBytes(signature_b64u), _te.encode(canon));
      if (!cryptoValid) errors.push("ECDSA P-256 verification failed");
    } catch (e) { errors.push(`Crypto verification error: ${e.message}`); }
  } else if (!signature_b64u) errors.push("Missing signature_b64u");

  return { valid: errors.length === 0 && cryptoValid, crypto_valid: cryptoValid, computed_receipt_sha256: calcSha, key_id: unsigned.key_id, errors };
}

export async function verifyDagOffline(dagBundle, trustRoot, opts = {}) {
  const errors = [];
  if (!dagBundle || typeof dagBundle !== "object") return { valid: false, errors: ["DAG bundle required"] };
  const { root_receipt, stage_receipts, merkle } = dagBundle;
  const rootRes = await verifyReceiptOffline(root_receipt, trustRoot, { ...opts, checkWasmBinding: false });
  if (!rootRes.valid) errors.push(...rootRes.errors.map((e) => `root_receipt: ${e}`));
  if (!Array.isArray(stage_receipts) || stage_receipts.length === 0) {
    errors.push("stage_receipts missing or empty");
    return { valid: false, errors };
  }
  let prevSha = null;
  const leaves = [];
  for (let i = 0; i < stage_receipts.length; i++) {
    const sr = stage_receipts[i], r = await verifyReceiptOffline(sr, trustRoot, opts);
    if (!r.valid) errors.push(...r.errors.map((e) => `stage[${i}] (${sr?.stage_id}): ${e}`));
    if ((sr.predecessor_receipt_sha256 ?? null) !== prevSha) errors.push(`stage[${i}] predecessor chain broken`);
    prevSha = r.computed_receipt_sha256;
    leaves.push(await sha256HexString(`AETHER_V5_LEAF:${prevSha}`));
    const proof = merkle?.proofs?.[i];
    if (!proof || proof.receipt_sha256 !== prevSha || !(await verifyMerkleProofOffline(proof, root_receipt?.merkle_root))) {
      errors.push(`stage[${i}] Merkle proof failed`);
    }
  }
  let cur = leaves;
  while (cur.length > 1) {
    const nxt = [];
    for (let i = 0; i < cur.length; i += 2) nxt.push(await sha256HexString(`AETHER_V5_NODE:${cur[i]}:${i + 1 < cur.length ? cur[i + 1] : cur[i]}`));
    cur = nxt;
  }
  if (cur[0] !== root_receipt?.merkle_root) errors.push("Recomputed Merkle root mismatch");
  return { valid: errors.length === 0, merkle_root: root_receipt?.merkle_root, stage_count: stage_receipts.length, errors };
}

export class AetherV51Client {
  constructor(baseUrl, { trustRoot = null, apiKey = null, allowInsecureTofu = false, minTrustRootVersion = 2, headers = {} } = {}) {
    this.baseUrl = String(baseUrl || "").replace(/\/+$/, "");
    this.trustRoot = trustRoot;
    this.apiKey = apiKey;
    this.allowInsecureTofu = allowInsecureTofu;
    this.minTrustRootVersion = minTrustRootVersion;
    this.extraHeaders = headers;
  }

  _headers() {
    const h = { "content-type": "application/json", ...this.extraHeaders };
    if (this.apiKey) h["x-aether-key"] = this.apiKey;
    return h;
  }

  async _get(path) {
    const r = await fetch(`${this.baseUrl}${path}`, { headers: this._headers() });
    const data = await r.json();
    if (!r.ok) throw new Error(`HTTP ${r.status} on ${path}: ${data.error || JSON.stringify(data)}`);
    return data;
  }

  async _post(path, body) {
    const r = await fetch(`${this.baseUrl}${path}`, { method: "POST", headers: this._headers(), body: JSON.stringify(body) });
    const data = await r.json();
    if (!r.ok) throw new Error(`HTTP ${r.status} on ${path}: ${data.error || JSON.stringify(data)}`);
    return data;
  }

  async requirePinnedTrustRoot() {
    if (this.trustRoot) return this.trustRoot;
    if (!this.allowInsecureTofu) {
      throw new Error("SPHRAGIS III Security Error: External pinned trustRoot is mandatory when verify=true.");
    }
    this.trustRoot = await this._get("/v1/trust-root");
    return this.trustRoot;
  }

  health() { return this._get("/v1/health"); }
  revocations() { return this._get("/v1/revocations"); }
  telemetry() { return this._get("/v1/telemetry"); }
  genomes(includeDeferred = false) { return this._get(`/v1/genomes${includeDeferred ? "?include_deferred=1" : ""}`); }
  qualify() { return this._get("/qualify"); }
  dagTemplates() { return this._get("/v1/dag/templates"); }

  async execute(kernelOrAlg, params = {}, { mode = "auto", cache = true, budget = null, verify = true } = {}) {
    const tr = verify ? await this.requirePinnedTrustRoot() : null;
    const res = await this._post("/v1/execute", { kernel: kernelOrAlg, params, mode, cache, budget });
    if (verify) {
      const v = await verifyReceiptOffline(res.receipt, tr, { allowGraceKeys: false, minTrustRootVersion: this.minTrustRootVersion });
      if (!v.valid) throw new Error(`SPHRAGIS III verification failed: ${v.errors.join("; ")}`);
      res.offline_verified = v;
    }
    return res;
  }

  async executeDag(spec, { verify = true } = {}) {
    const tr = verify ? await this.requirePinnedTrustRoot() : null;
    const res = await this._post("/v1/dag", spec);
    if (verify) {
      const v = await verifyDagOffline(res, tr, { allowGraceKeys: false, minTrustRootVersion: this.minTrustRootVersion });
      if (!v.valid) throw new Error(`SPHRAGIS III DAG verification failed: ${v.errors.join("; ")}`);
      res.offline_verified = v;
    }
    return res;
  }
}
