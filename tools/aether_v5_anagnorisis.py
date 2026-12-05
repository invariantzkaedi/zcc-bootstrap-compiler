#!/usr/bin/env python3
"""ZKAEDI AETHER v5.0 — ANAGNORISIS 10,000 Preregistered Blind Holdout Workloads (Zero assert)."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "releases" / "aether-v5.0-athanasia"
WASM_SCALAR = ROOT / "workers" / "aether-v5-athanasia" / "src" / "wasm" / "aether_v5_scalar.wasm"
WASM_SIMD = ROOT / "workers" / "aether-v5-athanasia" / "src" / "wasm" / "aether_v5_simd128.wasm"

BLIND_SPEC = {
    "dev_seed_range": [1000, 1999],
    "validation_seed_range": [2000, 9999],
    "blind_holdout_seed_base": 90000001,
    "workload_count": 10000,
}
SEED_COMMITMENT_SHA256 = hashlib.sha256(json.dumps(BLIND_SPEC, sort_keys=True).encode("utf-8")).hexdigest()

NODE_ANAGNORISIS_JS = r"""
import fs from "node:fs";
import crypto from "node:crypto";

const scalarBytes = fs.readFileSync(process.argv[2]);
const simdBytes = fs.readFileSync(process.argv[3]);
const sc = (await WebAssembly.instantiate(scalarBytes, {})).instance.exports;
const sm = (await WebAssembly.instantiate(simdBytes, {})).instance.exports;

const WORKLOADS = Number(process.argv[4]);
const BASE_SEED = Number(process.argv[5]);
let rng = (BASE_SEED ^ 0xa5a55a5a) >>> 0;
function nextU32() {
  let x = rng >>> 0;
  x ^= x << 13; x ^= x >>> 17; x ^= x << 5;
  rng = x >>> 0;
  return rng;
}

const byFamily = {};
let passed = 0;
const failures = [];

function checkWorkload(family, ok, detail) {
  byFamily[family] = (byFamily[family] || 0) + 1;
  if (ok) passed += 1;
  else if (failures.length < 20) failures.push({ family, detail });
}

for (let w = 0; w < WORKLOADS; w++) {
  const famIdx = w % 8;
  const seed = (BASE_SEED + w) | 0;

  if (famIdx === 0) {
    // Blind vec_fma_like_f32 (arbitrary n in 16..512, random float inputs, exact U32 bit match)
    const n = 16 + (nextU32() % 497);
    const scA = new Float32Array(sc.memory.buffer, sc.aether_buf_a() >>> 0, n);
    const scB = new Float32Array(sc.memory.buffer, sc.aether_buf_b() >>> 0, n);
    const scC = new Float32Array(sc.memory.buffer, sc.aether_buf_c() >>> 0, n);
    const smA = new Float32Array(sm.memory.buffer, sm.aether_buf_a() >>> 0, n);
    const smB = new Float32Array(sm.memory.buffer, sm.aether_buf_b() >>> 0, n);
    const smC = new Float32Array(sm.memory.buffer, sm.aether_buf_c() >>> 0, n);
    for (let i = 0; i < n; i++) {
      scA[i] = smA[i] = Math.fround(((nextU32() % 4096) - 2048) / 128.0);
      scB[i] = smB[i] = Math.fround(((nextU32() % 4096) - 2048) / 128.0);
      scC[i] = smC[i] = Math.fround(((nextU32() % 4096) - 2048) / 128.0);
    }
    sc.aether_vec_fma_like_f32(n);
    sm.aether_vec_fma_like_f32(n);
    const u1 = new Uint32Array(sc.memory.buffer, sc.aether_buf_out() >>> 0, n);
    const u2 = new Uint32Array(sm.memory.buffer, sm.aether_buf_out() >>> 0, n);
    let ok = true;
    for (let i = 0; i < n; i++) if (u1[i] !== u2[i]) { ok = false; break; }
    checkWorkload("blind_vec_fma", ok, `w=${w}`);
  } else if (famIdx === 1) {
    // Blind dot_i16_s (multiple of 8 in 8..512)
    const n = 8 * (1 + (nextU32() % 64));
    sc.aether_init_fixtures(seed); sm.aether_init_fixtures(seed);
    const r1 = sc.aether_dot_i16_s(n) | 0;
    const r2 = sm.aether_dot_i16_s(n) | 0;
    const a16 = new Int16Array(sc.memory.buffer, sc.aether_buf_i16_a() >>> 0, n);
    const b16 = new Int16Array(sc.memory.buffer, sc.aether_buf_i16_b() >>> 0, n);
    let ref = 0;
    for (let i = 0; i < n; i++) ref = (ref + a16[i] * b16[i]) | 0;
    checkWorkload("blind_dot_i16", r1 === r2 && r1 === ref, `w=${w} r1=${r1} ref=${ref}`);
  } else if (famIdx === 2) {
    // Blind sha256_bytes (random bytes 0..512)
    const len = nextU32() % 513;
    const h1 = new Uint8Array(sc.memory.buffer, sc.aether_buf_hash() >>> 0, len);
    const h2 = new Uint8Array(sm.memory.buffer, sm.aether_buf_hash() >>> 0, len);
    for (let i = 0; i < len; i++) h1[i] = h2[i] = nextU32() & 0xff;
    sc.aether_sha256_bytes(len); sm.aether_sha256_bytes(len);
    const d1 = Buffer.from(new Uint8Array(sc.memory.buffer, sc.aether_buf_sha256() >>> 0, 32)).toString("hex");
    const d2 = Buffer.from(new Uint8Array(sm.memory.buffer, sm.aether_buf_sha256() >>> 0, 32)).toString("hex");
    const exp = crypto.createHash("sha256").update(h1).digest("hex");
    checkWorkload("blind_sha256", d1 === d2 && d1 === exp, `w=${w}`);
  } else if (famIdx === 3) {
    // Blind fft_1d (n in {8, 16, 32, 64}, forward -> inverse roundtrip)
    const n = [8, 16, 32, 64][nextU32() % 4];
    const re0 = new Float32Array(n), im0 = new Float32Array(n);
    const reV = new Float32Array(sc.memory.buffer, sc.aether_buf_fft_re() >>> 0, n);
    const imV = new Float32Array(sc.memory.buffer, sc.aether_buf_fft_im() >>> 0, n);
    for (let i = 0; i < n; i++) {
      re0[i] = reV[i] = Math.fround(((nextU32() % 128) - 64) / 32.0);
      im0[i] = imV[i] = Math.fround(((nextU32() % 128) - 64) / 32.0);
    }
    sc.aether_fft_1d(n, 0);
    const fwd = new Float32Array(sc.memory.buffer, sc.aether_buf_out() >>> 0, n * 2);
    for (let i = 0; i < n; i++) { reV[i] = fwd[i]; imV[i] = fwd[n + i]; }
    sc.aether_fft_1d(n, 1);
    const inv = new Float32Array(sc.memory.buffer, sc.aether_buf_out() >>> 0, n * 2);
    let ok = true;
    for (let i = 0; i < n; i++) if (Math.abs(inv[i] - re0[i]) > 0.01 || Math.abs(inv[n + i] - im0[i]) > 0.01) { ok = false; break; }
    checkWorkload("blind_fft_roundtrip", ok, `w=${w} n=${n}`);
  } else if (famIdx === 4) {
    // Blind gemm_i8 (dim in {4, 8, 12, 16})
    const n = [4, 8, 12, 16][nextU32() % 4];
    const a1 = new Int8Array(sc.memory.buffer, sc.aether_buf_i8_a() >>> 0, n * n);
    const b1 = new Int8Array(sc.memory.buffer, sc.aether_buf_i8_b() >>> 0, n * n);
    const a2 = new Int8Array(sm.memory.buffer, sm.aether_buf_i8_a() >>> 0, n * n);
    const b2 = new Int8Array(sm.memory.buffer, sm.aether_buf_i8_b() >>> 0, n * n);
    for (let i = 0; i < n * n; i++) { a1[i] = a2[i] = ((nextU32() & 255) << 24) >> 24; b1[i] = b2[i] = ((nextU32() & 255) << 24) >> 24; }
    sc.aether_gemm_i8(n); sm.aether_gemm_i8(n);
    const c1 = new Int32Array(sc.memory.buffer, sc.aether_buf_i32_c() >>> 0, n * n);
    const c2 = new Int32Array(sm.memory.buffer, sm.aether_buf_i32_c() >>> 0, n * n);
    let ok = true;
    for (let r = 0; r < n && ok; r++) for (let c = 0; c < n && ok; c++) {
      let s = 0; for (let k = 0; k < n; k++) s += a1[r * n + k] * b1[k * n + c];
      if (c1[r * n + c] !== s || c2[r * n + c] !== s) ok = false;
    }
    checkWorkload("blind_gemm_i8", ok, `w=${w} n=${n}`);
  } else if (famIdx === 5) {
    // Blind interval_poly_f32 (deg in 1..6, random point enclosure)
    const n = 16, deg = 1 + (nextU32() % 6);
    sc.aether_init_fixtures(seed); sm.aether_init_fixtures(seed);
    const cA = new Float32Array(sc.memory.buffer, sc.aether_buf_iv_coeff() >>> 0, 16);
    const sC = new Float32Array(sm.memory.buffer, sm.aether_buf_iv_coeff() >>> 0, 16);
    for (let d = 0; d <= deg; d++) cA[d] = sC[d] = Math.fround(((nextU32() % 200) - 100) / 100.0);
    sc.aether_interval_poly_f32(n, deg); sm.aether_interval_poly_f32(n, deg);
    const xLo = new Float32Array(sc.memory.buffer, sc.aether_buf_iv_in_lo() >>> 0, n);
    const xHi = new Float32Array(sc.memory.buffer, sc.aether_buf_iv_in_hi() >>> 0, n);
    const o1 = new Float32Array(sc.memory.buffer, sc.aether_buf_out() >>> 0, n * 2);
    const o2 = new Float32Array(sm.memory.buffer, sm.aether_buf_out() >>> 0, n * 2);
    let ok = true;
    for (let i = 0; i < n; i++) {
      const xm = 0.5 * (xLo[i] + xHi[i]);
      let ex = cA[deg]; for (let d = deg - 1; d >= 0; d--) ex = ex * xm + cA[d];
      if (o1[i] !== o2[i] || o1[n + i] !== o2[n + i] || !(o1[i] <= ex && ex <= o1[n + i])) { ok = false; break; }
    }
    checkWorkload("blind_interval_poly", ok, `w=${w} deg=${deg}`);
  } else if (famIdx === 6) {
    // Blind monte_carlo_sim scalar==simd128
    const paths = 64 + (nextU32() % 256);
    sc.aether_monte_carlo_sim(paths, seed); sm.aether_monte_carlo_sim(paths, seed);
    const m1 = new Uint32Array(sc.memory.buffer, sc.aether_buf_mc_out() >>> 0, 8);
    const m2 = new Uint32Array(sm.memory.buffer, sm.aether_buf_mc_out() >>> 0, 8);
    let ok = true;
    for (let i = 0; i < 8; i++) if (m1[i] !== m2[i]) { ok = false; break; }
    checkWorkload("blind_monte_carlo", ok, `w=${w}`);
  } else {
    // Blind fnv1a_hash32 scalar==simd128
    const n = 16 + (nextU32() % 512);
    sc.aether_init_fixtures(seed); sm.aether_init_fixtures(seed);
    const h1 = sc.aether_fnv1a_hash32(n) >>> 0;
    const h2 = sm.aether_fnv1a_hash32(n) >>> 0;
    checkWorkload("blind_fnv1a", h1 === h2, `w=${w}`);
  }

  if ((w + 1) % 2500 === 0) {
    console.error(`[anagnorisis] progress ${w + 1}/${WORKLOADS} (passed=${passed})`);
  }
}

console.log(JSON.stringify({
  independent_workloads: WORKLOADS,
  passed_workloads: passed,
  failed_workloads: WORKLOADS - passed,
  by_family: byFamily,
  failures,
}));
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", type=Path, default=RELEASE_DIR / "ANAGNORISIS_BLIND_HOLDOUT_REPORT.json")
    ap.add_argument("--challenge-seed", type=int, default=None)
    args = ap.parse_args()

    ext_seed = args.challenge_seed
    if ext_seed is None and os.environ.get("AETHER_CHALLENGE_SEED"):
        ext_seed = int(os.environ["AETHER_CHALLENGE_SEED"])
    seed_base = (int(ext_seed) & 0x7FFFFFFF) if ext_seed is not None else int(BLIND_SPEC["blind_holdout_seed_base"])
    if seed_base == 0:
        seed_base = 1
    seed_source = "external_challenge_seed" if ext_seed is not None else "preregistered_default"

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".mjs", dir=ROOT, delete=False, encoding="utf-8") as tf:
        tf.write(NODE_ANAGNORISIS_JS)
        script_path = Path(tf.name)
    try:
        t0 = time.time()
        print(f"[{time.strftime('%H:%M:%S')}] Starting ANAGNORISIS 10,000 blind holdout workloads (seed_base={seed_base}, source={seed_source})...", flush=True)
        raw = subprocess.check_output(
            ["node", str(script_path), str(WASM_SCALAR), str(WASM_SIMD), str(BLIND_SPEC["workload_count"]), str(seed_base)],
            cwd=ROOT,
            text=True,
        )
        res = json.loads(raw)
        res["version"] = "5.0.0"
        res["seed_source"] = seed_source
        res["challenge_seed_used"] = seed_base
        res["preregistered_seed_commitment_sha256"] = SEED_COMMITMENT_SHA256
        res["seed_separation"] = BLIND_SPEC
        res["elapsed_sec"] = round(time.time() - t0, 3)
        res["evidence_class"] = "OBSERVED"
        if res["independent_workloads"] != 10000 or res["failed_workloads"] != 0:
            raise RuntimeError(f"ANAGNORISIS failed: {res['failures']}")
        args.output.write_text(json.dumps(res, indent=2), encoding="utf-8")
        print(f"[{time.strftime('%H:%M:%S')}] ANAGNORISIS PASS: {res['passed_workloads']}/{res['independent_workloads']} independent blind workloads in {res['elapsed_sec']}s", flush=True)
        return 0
    finally:
        script_path.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
