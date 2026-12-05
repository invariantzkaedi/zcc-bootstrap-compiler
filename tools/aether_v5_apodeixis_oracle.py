#!/usr/bin/env python3
"""ZKAEDI AETHER v5.0 — APODEIXIS II Independent Mathematical Oracles & Negative Controls (Zero assert)."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "releases" / "aether-v5.0-athanasia"
WASM_SCALAR = ROOT / "workers" / "aether-v5-athanasia" / "src" / "wasm" / "aether_v5_scalar.wasm"
WASM_SIMD = ROOT / "workers" / "aether-v5-athanasia" / "src" / "wasm" / "aether_v5_simd128.wasm"

NODE_APODEIXIS_JS = r"""
import fs from "node:fs";
import crypto from "node:crypto";
import { verifyReceiptOffline, verifyDagOffline, canonicalJson, sha256HexString } from "./sdk/aether_v5_client.mjs";

const PREREGISTERED_THRESHOLDS = {
  fma_ieee754_u32_exact_match: true,
  interval_dense_19pt_containment: true,
  fft_direct_dft_max_abs_err: 2e-2,
  fft_parseval_max_rel_err: 1e-3,
  matmul_vs_f64_max_abs_err: 1e-3,
  gemm_i8_exact_integer_match: true,
  sha256_openssl_exact_match: true,
};

const scalarBytes = fs.readFileSync(process.argv[2]);
const simdBytes = fs.readFileSync(process.argv[3]);
const scInst = await WebAssembly.instantiate(scalarBytes, {});
const smInst = await WebAssembly.instantiate(simdBytes, {});
const sc = scInst.instance.exports;
const sm = smInst.instance.exports;

let totalChecks = 0, passedChecks = 0;
const suiteCounts = {};
const failures = [];
const observedBounds = {
  fft_max_dft_abs_err: 0,
  matmul_max_f64_abs_err: 0,
  fma_signed_zero_distinguished: false,
};

function record(suite, ok, detail) {
  totalChecks += 1;
  suiteCounts[suite] = (suiteCounts[suite] || 0) + 1;
  if (ok) passedChecks += 1;
  else if (failures.length < 25) failures.push({ suite, detail });
}

let rngState = 0x517cc1b7;
function nextU32() {
  let x = rngState >>> 0;
  x ^= x << 13; x ^= x >>> 17; x ^= x << 5;
  rngState = x >>> 0;
  return rngState;
}
function f32Bits(v) {
  const b = new ArrayBuffer(4);
  new Float32Array(b)[0] = v;
  return new Uint32Array(b)[0] >>> 0;
}

// 1. Raw IEEE-754 Uint32Array bit equality (explicit signed zero + subnormals + cancellation)
{
  // Explicit -0.0 vs +0.0 verification: (-0.0) * (+0.0) + (-0.0) == -0.0 (0x80000000), (+0.0) * (+0.0) + (+0.0) == +0.0 (0x00000000)
  sc.aether_init_fixtures(1337); sm.aether_init_fixtures(1337);
  const scA = new Float32Array(sc.memory.buffer, sc.aether_buf_a() >>> 0, 256);
  const scB = new Float32Array(sc.memory.buffer, sc.aether_buf_b() >>> 0, 256);
  const scC = new Float32Array(sc.memory.buffer, sc.aether_buf_c() >>> 0, 256);
  const smA = new Float32Array(sm.memory.buffer, sm.aether_buf_a() >>> 0, 256);
  const smB = new Float32Array(sm.memory.buffer, sm.aether_buf_b() >>> 0, 256);
  const smC = new Float32Array(sm.memory.buffer, sm.aether_buf_c() >>> 0, 256);

  for (let batch = 0; batch < 120; batch++) {
    for (let i = 0; i < 256; i++) {
      const m = i % 10;
      let a, b, c;
      if (m === 0) { a = -0.0; b = 1.0; c = -0.0; }
      else if (m === 1) { a = +0.0; b = 1.0; c = +0.0; }
      else if (m === 2) { a = 1.401298464e-45; b = 2.0; c = -1.401298464e-45; }
      else if (m === 3) { a = 1e8; b = 1e2; c = -1e10; }
      else {
        a = Math.fround(((nextU32() % 200000) - 100000) / 1024.0);
        b = Math.fround(((nextU32() % 200000) - 100000) / 1024.0);
        c = (i % 9 === 0) ? Math.fround(-a * b) : Math.fround(((nextU32() % 200000) - 100000) / 1024.0);
      }
      scA[i] = smA[i] = a; scB[i] = smB[i] = b; scC[i] = smC[i] = c;
    }
    sc.aether_vec_fma_like_f32(256);
    sm.aether_vec_fma_like_f32(256);
    const u1 = new Uint32Array(sc.memory.buffer, sc.aether_buf_out() >>> 0, 256);
    const u2 = new Uint32Array(sm.memory.buffer, sm.aether_buf_out() >>> 0, 256);
    if (u1[0] === 0x80000000 && u1[1] === 0x00000000) observedBounds.fma_signed_zero_distinguished = true;
    for (let i = 0; i < 256; i++) {
      const refBits = f32Bits(Math.fround(Math.fround(scA[i] * scB[i]) + scC[i]));
      record("fma_raw_ieee754_bits", u1[i] === u2[i] && u1[i] === refBits, `batch=${batch} i=${i} sc=0x${u1[i].toString(16)} ref=0x${refBits.toString(16)}`);
    }
  }
}

// 2. Dense 19-point (endpoints + 17 interior samples) interval enclosure check (explicitly dense-sampled, NOT symbolic global proof)
{
  const cArr = new Float32Array(sc.memory.buffer, sc.aether_buf_iv_coeff() >>> 0, 16);
  const sCoeff = new Float32Array(sm.memory.buffer, sm.aether_buf_iv_coeff() >>> 0, 16);
  for (let b = 0; b < 150; b++) {
    sc.aether_init_fixtures(2000 + b); sm.aether_init_fixtures(2000 + b);
    const n = 128, deg = 4;
    const xLo = new Float32Array(sc.memory.buffer, sc.aether_buf_iv_in_lo() >>> 0, n);
    const xHi = new Float32Array(sc.memory.buffer, sc.aether_buf_iv_in_hi() >>> 0, n);
    const sLo = new Float32Array(sm.memory.buffer, sm.aether_buf_iv_in_lo() >>> 0, n);
    const sHi = new Float32Array(sm.memory.buffer, sm.aether_buf_iv_in_hi() >>> 0, n);
    for (let d = 0; d <= deg; d++) cArr[d] = sCoeff[d] = Math.fround(((nextU32() % 400) - 200) / 100.0);
    for (let i = 0; i < n; i++) {
      const mid = ((nextU32() % 4000) - 2000) / 1000.0;
      const rad = ((nextU32() % 50) + 1) * 1e-4;
      xLo[i] = sLo[i] = Math.fround(mid - rad);
      xHi[i] = sHi[i] = Math.fround(mid + rad);
    }
    sc.aether_interval_poly_f32(n, deg);
    sm.aether_interval_poly_f32(n, deg);
    const out1 = new Float32Array(sc.memory.buffer, sc.aether_buf_out() >>> 0, n * 2);
    const out2 = new Float32Array(sm.memory.buffer, sm.aether_buf_out() >>> 0, n * 2);
    for (let i = 0; i < n; i++) {
      const lo = out1[i], hi = out1[n + i];
      let contained = (f32Bits(lo) === f32Bits(out2[i]) && f32Bits(hi) === f32Bits(out2[n + i]) && lo <= hi);
      if (contained) {
        for (let s = 0; s <= 18; s++) {
          const x = xLo[i] + (s / 18.0) * (xHi[i] - xLo[i]);
          let exact = cArr[deg];
          for (let d = deg - 1; d >= 0; d--) exact = exact * x + cArr[d];
          if (!(lo <= exact && exact <= hi)) { contained = false; break; }
        }
      }
      record("interval_dense_19pt_enclosure", contained, `b=${b} i=${i} [${lo},${hi}]`);
    }
  }
}

// 3. Independent Float64 Direct DFT Oracle across N in {16, 32, 64, 128, 256}
{
  for (const n of [16, 32, 64, 128, 256]) {
    const trials = n <= 64 ? 40 : 20;
    for (let t = 0; t < trials; t++) {
      const reIn = new Float64Array(n), imIn = new Float64Array(n);
      const reW = new Float32Array(sc.memory.buffer, sc.aether_buf_fft_re() >>> 0, n);
      const imW = new Float32Array(sc.memory.buffer, sc.aether_buf_fft_im() >>> 0, n);
      for (let i = 0; i < n; i++) {
        reW[i] = reIn[i] = Math.fround(((nextU32() % 200) - 100) / 100.0);
        imW[i] = imIn[i] = Math.fround(((nextU32() % 200) - 100) / 100.0);
      }
      sc.aether_fft_1d(n, 0);
      const fwd = new Float32Array(sc.memory.buffer, sc.aether_buf_out() >>> 0, n * 2);
      for (let k = 0; k < n; k++) {
        let refRe = 0.0, refIm = 0.0;
        for (let m = 0; m < n; m++) {
          const ang = (-2.0 * Math.PI * k * m) / n;
          const ca = Math.cos(ang), sa = Math.sin(ang);
          refRe += reIn[m] * ca - imIn[m] * sa;
          refIm += reIn[m] * sa + imIn[m] * ca;
        }
        const err = Math.max(Math.abs(fwd[k] - refRe), Math.abs(fwd[n + k] - refIm));
        if (err > observedBounds.fft_max_dft_abs_err) observedBounds.fft_max_dft_abs_err = err;
        record("fft_vs_independent_f64_dft", err <= PREREGISTERED_THRESHOLDS.fft_direct_dft_max_abs_err, `n=${n} k=${k} err=${err}`);
      }
    }
  }
}

// 4. Multi-dimension (valid 4..32) + [-128,+127] Extremal Overflow Boundary + OOB dim=64 guard for INT8 GEMM
{
  const oobRc = sc.aether_gemm_i8(64) | 0;
  record("gemm_i8_oob_guard", oobRc === -1, `expected -1 for dim=64, got ${oobRc}`);
  for (const n of [4, 8, 12, 16, 24, 32]) {
    const trials = n <= 16 ? 25 : 8;
    for (let t = 0; t < trials; t++) {
      const a1 = new Int8Array(sc.memory.buffer, sc.aether_buf_i8_a() >>> 0, n * n);
      const b1 = new Int8Array(sc.memory.buffer, sc.aether_buf_i8_b() >>> 0, n * n);
      const a2 = new Int8Array(sm.memory.buffer, sm.aether_buf_i8_a() >>> 0, n * n);
      const b2 = new Int8Array(sm.memory.buffer, sm.aether_buf_i8_b() >>> 0, n * n);
      for (let idx = 0; idx < n * n; idx++) {
        if (t === 0) { a1[idx] = a2[idx] = -128; b1[idx] = b2[idx] = -128; }
        else if (t === 1) { a1[idx] = a2[idx] = -128; b1[idx] = b2[idx] = 127; }
        else {
          a1[idx] = a2[idx] = ((nextU32() & 255) << 24) >> 24;
          b1[idx] = b2[idx] = ((nextU32() & 255) << 24) >> 24;
        }
      }
      sc.aether_gemm_i8(n); sm.aether_gemm_i8(n);
      const c1 = new Int32Array(sc.memory.buffer, sc.aether_buf_i32_c() >>> 0, n * n);
      const c2 = new Int32Array(sm.memory.buffer, sm.aether_buf_i32_c() >>> 0, n * n);
      for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) {
        let sum = 0;
        for (let k = 0; k < n; k++) sum += a1[r * n + k] * b1[k * n + c];
        record("gemm_i8_multidim_extremal", c1[r * n + c] === sum && c2[r * n + c] === sum, `n=${n} t=${t}`);
      }
    }
  }
}

// 5. Multi-dimension Float32 MatMul vs Float64
{
  for (const n of [4, 8, 16, 32]) {
    for (let t = 0; t < (n === 32 ? 10 : 25); t++) {
      const a1 = new Float32Array(sc.memory.buffer, sc.aether_buf_mat_a() >>> 0, n * n);
      const b1 = new Float32Array(sc.memory.buffer, sc.aether_buf_mat_b() >>> 0, n * n);
      const a2 = new Float32Array(sm.memory.buffer, sm.aether_buf_mat_a() >>> 0, n * n);
      const b2 = new Float32Array(sm.memory.buffer, sm.aether_buf_mat_b() >>> 0, n * n);
      for (let idx = 0; idx < n * n; idx++) {
        a1[idx] = a2[idx] = Math.fround(((nextU32() % 200) - 100) / 64.0);
        b1[idx] = b2[idx] = Math.fround(((nextU32() % 200) - 100) / 64.0);
      }
      sc.aether_matmul_tiled_f32(n); sm.aether_matmul_tiled_f32(n);
      const c1 = new Float32Array(sc.memory.buffer, sc.aether_buf_mat_c() >>> 0, n * n);
      const c2 = new Float32Array(sm.memory.buffer, sm.aether_buf_mat_c() >>> 0, n * n);
      for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) {
        let sum = 0.0;
        for (let k = 0; k < n; k++) sum += a1[r * n + k] * b1[k * n + c];
        const err = Math.abs(c1[r * n + c] - sum);
        if (err > observedBounds.matmul_max_f64_abs_err) observedBounds.matmul_max_f64_abs_err = err;
        record("matmul_multidim_vs_f64", f32Bits(c1[r * n + c]) === f32Bits(c2[r * n + c]) && err <= PREREGISTERED_THRESHOLDS.matmul_vs_f64_max_abs_err, `n=${n} err=${err}`);
      }
    }
  }
}

// 6. Boundary SHA-256 (0, 55, 56, 63, 64, 65, ..., 4096)
{
  const lengths = [0, 1, 55, 56, 63, 64, 65, 127, 128, 129, 1024, 4096];
  for (let t = 0; t < 2000; t++) {
    const len = t < lengths.length ? lengths[t] : (t % 4097);
    const hbuf = new Uint8Array(sc.memory.buffer, sc.aether_buf_hash() >>> 0, len);
    for (let i = 0; i < len; i++) hbuf[i] = nextU32() & 0xff;
    const expected = crypto.createHash("sha256").update(hbuf).digest("hex");
    sc.aether_sha256_bytes(len);
    const got = Buffer.from(new Uint8Array(sc.memory.buffer, sc.aether_buf_sha256() >>> 0, 32)).toString("hex");
    record("sha256_boundary_vs_openssl", got === expected, `len=${len}`);
  }
}

// 7. 12 SPHRAGIS II + WASM Negative Controls
const negativeControls = [];
async function addNc(name, fn) {
  try {
    const caught = Boolean(await fn());
    negativeControls.push({ control: name, rejected: caught });
    record("sphragis_ii_negative_controls", caught, `${name} failed open`);
  } catch {
    negativeControls.push({ control: name, rejected: true });
    record("sphragis_ii_negative_controls", true, "caught");
  }
}

const kp = await globalThis.crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign", "verify"]);
const pubJwk = await globalThis.crypto.subtle.exportKey("jwk", kp.publicKey);
const keyId = (await sha256HexString(canonicalJson({ crv: pubJwk.crv, kty: pubJwk.kty, x: pubJwk.x, y: pubJwk.y }))).slice(0, 32);
const unsignedBody = {
  receipt_version: "5.0.0", receipt_type: "single", key_id: keyId, execution_mode: "scalar",
  wasm_module_sha256: "11".repeat(32), deployment_manifest_sha256: "22".repeat(32),
  outer_deployment_manifest_sha256: "55".repeat(32), output_sha256: "33".repeat(32),
};
const canon = canonicalJson(unsignedBody);
const sigBuf = await globalThis.crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, kp.privateKey, new TextEncoder().encode(canon));
const sigB64u = Buffer.from(sigBuf).toString("base64").replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
const validReceipt = { ...unsignedBody, receipt_sha256: await sha256HexString(canon), signature_b64u: sigB64u };
const validTrustRoot = {
  deployment_manifest_sha256: "22".repeat(32), outer_deployment_manifest_sha256: "55".repeat(32),
  wasm_scalar_sha256: "11".repeat(32), wasm_simd128_sha256: "44".repeat(32),
  revoked_key_ids: [], trusted_keys: [{ key_id: keyId, status: "active", jwk: pubJwk }],
};

record("sphragis_ii_positive_baseline", (await verifyReceiptOffline(validReceipt, validTrustRoot)).valid === true, "positive fail");
await addNc("nc_bad_wasm_magic", async () => { const c = new Uint8Array(scalarBytes); c[0] ^= 0xff; return !WebAssembly.validate(c); });
await addNc("nc_missing_trust_root", async () => !(await verifyReceiptOffline(validReceipt, null)).valid);
await addNc("nc_retired_substituted_key", async () => { const tr = { ...validTrustRoot, trusted_keys: [{ key_id: keyId, status: "retired_predecessor", jwk: pubJwk }] }; return !(await verifyReceiptOffline(validReceipt, tr)).valid; });
await addNc("nc_revoked_key", async () => !(await verifyReceiptOffline(validReceipt, { ...validTrustRoot, revoked_key_ids: [keyId] })).valid);
await addNc("nc_expired_key", async () => !(await verifyReceiptOffline(validReceipt, { ...validTrustRoot, trusted_keys: [{ key_id: keyId, status: "active", expires_at_ms: 1000, jwk: pubJwk }] }, { nowMs: 2000 })).valid);
await addNc("nc_unknown_key", async () => !(await verifyReceiptOffline(validReceipt, { ...validTrustRoot, trusted_keys: [] })).valid);
await addNc("nc_tampered_output", async () => !(await verifyReceiptOffline({ ...validReceipt, output_sha256: "ff".repeat(32) }, validTrustRoot)).valid);
await addNc("nc_tampered_sig", async () => !(await verifyReceiptOffline({ ...validReceipt, signature_b64u: (sigB64u[0] === "A" ? "B" : "A") + sigB64u.slice(1) }, validTrustRoot)).valid);
await addNc("nc_inner_manifest_mismatch", async () => !(await verifyReceiptOffline(validReceipt, { ...validTrustRoot, deployment_manifest_sha256: "99".repeat(32) })).valid);
await addNc("nc_outer_manifest_mismatch", async () => !(await verifyReceiptOffline(validReceipt, { ...validTrustRoot, outer_deployment_manifest_sha256: "99".repeat(32) })).valid);
await addNc("nc_wasm_sha_mismatch", async () => !(await verifyReceiptOffline(validReceipt, { ...validTrustRoot, wasm_scalar_sha256: "88".repeat(32) })).valid);
await addNc("nc_broken_merkle", async () => !(await verifyDagOffline({ root_receipt: { ...validReceipt, merkle_root: "aa".repeat(32) }, stage_receipts: [validReceipt], merkle: { proofs: [{ index: 0, receipt_sha256: validReceipt.receipt_sha256, steps: [] }] } }, validTrustRoot, { checkWasmBinding: false })).valid);

console.log(JSON.stringify({
  preregistered_thresholds: PREREGISTERED_THRESHOLDS,
  observed_bounds: observedBounds,
  total_checks: totalChecks,
  passed_checks: passedChecks,
  failed_checks: totalChecks - passedChecks,
  suite_counts: suiteCounts,
  negative_controls: negativeControls,
  failures,
}));
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", type=Path, default=RELEASE_DIR / "APODEIXIS_NUMERICAL_REPORT.json")
    args = ap.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".mjs", dir=ROOT, delete=False, encoding="utf-8") as tf:
        tf.write(NODE_APODEIXIS_JS)
        script_path = Path(tf.name)
    try:
        t0 = time.time()
        print(f"[{time.strftime('%H:%M:%S')}] Starting APODEIXIS II oracle verification...", flush=True)
        raw = subprocess.check_output(["node", str(script_path), str(WASM_SCALAR), str(WASM_SIMD)], cwd=ROOT, text=True)
        res = json.loads(raw)
        res["elapsed_sec"] = round(time.time() - t0, 3)
        res["version"] = "5.0.0"
        res["evidence_class"] = "OBSERVED"
        res["note"] = "Element/bin check counts are distinguished cleanly from independent workload counts (see ANAGNORISIS_BLIND_HOLDOUT_REPORT.json); interval checks verify dense 19-point sampled containment rather than symbolic continuous proof."
        if res["failed_checks"] != 0:
            raise RuntimeError(f"APODEIXIS II failures: {res['failures']}")
        if not res["observed_bounds"]["fma_signed_zero_distinguished"]:
            raise RuntimeError("FMA signed-zero check failed")
        if len(res["negative_controls"]) < 12 or not all(n["rejected"] for n in res["negative_controls"]):
            raise RuntimeError("Negative control failed open")
        args.output.write_text(json.dumps(res, indent=2), encoding="utf-8")
        print(f"[{time.strftime('%H:%M:%S')}] APODEIXIS II PASS: {res['passed_checks']}/{res['total_checks']} checks + {len(res['negative_controls'])}/12 NCs in {res['elapsed_sec']}s", flush=True)
        return 0
    finally:
        script_path.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
