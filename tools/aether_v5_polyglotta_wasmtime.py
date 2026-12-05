#!/usr/bin/env python3
"""POLYGLOTTA Independent Wasmtime Cranelift 17-Kernel (34-Run) Scalar + SIMD128 Qualification (Zero assert)."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import struct
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "releases" / "aether-v5.0-athanasia"
SCALAR_WASM = ROOT / "workers" / "aether-v5-athanasia" / "src" / "wasm" / "aether_v5_scalar.wasm"
SIMD_WASM = ROOT / "workers" / "aether-v5-athanasia" / "src" / "wasm" / "aether_v5_simd128.wasm"


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def run_wasmtime_module(wasm_path: Path, expected_table: dict, seed: int = 1337) -> dict:
    import wasmtime

    cfg = wasmtime.Config()
    cfg.wasm_simd = True
    engine = wasmtime.Engine(cfg)
    raw = wasm_path.read_bytes()
    wasmtime.Module.validate(engine, raw)
    mod = wasmtime.Module(engine, raw)
    if len(mod.imports) != 0:
        raise RuntimeError(f"Expected 0 WASM imports in {wasm_path.name}, got {len(mod.imports)}")

    store = wasmtime.Store(engine)
    inst = wasmtime.Instance(store, mod, [])
    exports = inst.exports(store)
    mem = exports["memory"]

    def call(fn_name: str, *args: int):
        return exports[fn_name](store, *args)

    def read_mem(ptr_fn: str, size_bytes: int) -> bytes:
        ptr = int(call(ptr_fn)) & 0xFFFFFFFF
        return bytes(mem.read(store, ptr, ptr + size_bytes))

    call("aether_init_fixtures", seed)
    results = {}

    def record(kname: str, out_bytes: bytes, t0: float) -> None:
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        dig = sha256_bytes(out_bytes)
        exp_dig = expected_table[kname]["canonical_sha256"]
        if dig != exp_dig:
            raise RuntimeError(f"Wasmtime parity mismatch on {kname} ({wasm_path.name}): got {dig}, expected {exp_dig}")
        results[kname] = {"sha256": dig, "matched": True, "wall_ms": round(elapsed_ms, 4)}

    t0 = time.perf_counter()
    call("aether_vec_fma_like_f32", 1024)
    record("vec_fma_like_f32", read_mem("aether_buf_out", 1024 * 4), t0)

    t0 = time.perf_counter()
    dv = int(call("aether_dot_i16_s", 1024)) & 0xFFFFFFFF
    record("dot_i16_s", struct.pack("<I", dv), t0)

    t0 = time.perf_counter()
    fv = int(call("aether_fnv1a_hash32", 1024)) & 0xFFFFFFFF
    record("fnv1a_hash32", struct.pack("<I", fv), t0)

    t0 = time.perf_counter()
    call("aether_mandelbrot_tile", 32, 32, 64)
    record("mandelbrot_tile", read_mem("aether_buf_mandel", 1024 * 4), t0)

    t0 = time.perf_counter()
    call("aether_hamiltonian_step", 256, 32)
    record("hamiltonian_step", read_mem("aether_buf_out", 256 * 4), t0)

    t0 = time.perf_counter()
    acc = seed & 0xFFFFFFFF
    fn_anima = exports["aether_anima_micro_step"]
    for idx in range(25000):
        acc = int(fn_anima(store, acc, idx)) & 0xFFFFFFFF
    record("anima_micro_step", struct.pack("<I", acc), t0)

    t0 = time.perf_counter()
    call("aether_sha256_bytes", 1024)
    record("sha256_bytes", read_mem("aether_buf_sha256", 32), t0)

    t0 = time.perf_counter()
    call("aether_julia_tile", 32, 32, 64)
    record("julia_tile", read_mem("aether_buf_mandel", 1024 * 4), t0)

    t0 = time.perf_counter()
    call("aether_wave_1d_step", 256, 32)
    record("wave_1d_step", read_mem("aether_buf_out", 256 * 4), t0)

    t0 = time.perf_counter()
    call("aether_nbody_2d_step", 16, 16)
    record("nbody_2d_step", read_mem("aether_buf_out", 64 * 4), t0)

    t0 = time.perf_counter()
    call("aether_voronoi_field", 32, 32, 12, seed)
    record("voronoi_field", read_mem("aether_buf_mandel", 1024 * 4), t0)

    t0 = time.perf_counter()
    call("aether_fft_preset", 64, 0)
    call("aether_fft_1d", 64, 0)
    record("fft_1d", read_mem("aether_buf_out", 128 * 4), t0)

    t0 = time.perf_counter()
    call("aether_matmul_tiled_f32", 16)
    record("matmul_tiled_f32", read_mem("aether_buf_mat_c", 256 * 4), t0)

    t0 = time.perf_counter()
    call("aether_gemm_i8", 16)
    record("gemm_i8", read_mem("aether_buf_i32_c", 256 * 4), t0)

    t0 = time.perf_counter()
    call("aether_interval_poly_f32", 128, 4)
    record("interval_poly_f32", read_mem("aether_buf_out", 256 * 4), t0)

    t0 = time.perf_counter()
    call("aether_quat_julia_tile", 32, 32, 48)
    record("quat_julia_tile", read_mem("aether_buf_mandel", 1024 * 4), t0)

    t0 = time.perf_counter()
    call("aether_monte_carlo_sim", 256, seed)
    record("monte_carlo_sim", read_mem("aether_buf_mc_out", 8 * 4), t0)

    return {
        "wasm_bytes": len(raw),
        "external_imports": len(mod.imports),
        "simd_compiled": int(call("aether_simd_compiled")),
        "wasm_memory_bytes": int(mem.data_len(store)),
        "kernels": results,
    }


def main() -> int:
    import wasmtime

    ap = argparse.ArgumentParser()
    ap.add_argument("--output", type=Path, default=RELEASE_DIR / "POLYGLOTTA_WASMTIME_REPORT.json")
    args = ap.parse_args()

    auth = json.loads((RELEASE_DIR / "AUTHENTICATED_BUILD_MANIFEST.json").read_text(encoding="utf-8"))
    parity_table = auth["parity_table"]

    sc = run_wasmtime_module(SCALAR_WASM, parity_table)
    sm = run_wasmtime_module(SIMD_WASM, parity_table)

    # Negative control: corrupted WASM magic MUST fail validation cleanly
    neg_rejected = False
    try:
        eng = wasmtime.Engine()
        bad = b"\x00BAD" + SCALAR_WASM.read_bytes()[4:]
        wasmtime.Module.validate(eng, bad)
    except Exception:
        neg_rejected = True
    if not neg_rejected:
        raise RuntimeError("Negative control failed: corrupted WASM magic accepted by Wasmtime")

    ver = importlib.metadata.version("wasmtime")
    matched = sum(
        1
        for k in parity_table
        if sc["kernels"][k]["matched"] and sm["kernels"][k]["matched"]
    )
    report = {
        "version": "5.0.0",
        "runtime": "wasmtime-cranelift",
        "wasmtime_package_version": ver,
        "qualified_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "evidence_class": "OBSERVED",
        "kernels_matched": matched,
        "total_runs_verified": matched * 2,
        "all_34_match": matched == 17,
        "negative_control_bad_magic_rejected": neg_rejected,
        "scalar": sc,
        "simd128": sm,
        "VERDICT": "PASS" if (matched == 17 and neg_rejected) else "FAIL",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k not in ("scalar", "simd128")}, indent=2), flush=True)
    return 0 if report["VERDICT"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
