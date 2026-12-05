#!/usr/bin/env python3
"""
Reproducible Quickstart Benchmark Harness (zero AST asserts per ZCC-EF-0).
Measures exact wall-clock timings for ZCC onboarding workflows on Linux, WSL, macOS, and Windows.
"""

from __future__ import annotations

import json
import os
import pathlib
import platform
import shutil
import subprocess
import sys
import tempfile
import time

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from sdk.zcar_sdk import execute_zcar_vectors, verify_zcar_bundle  # noqa: E402


def timed_call(fn: object) -> tuple[float, object]:
    t0 = time.perf_counter()
    res = fn()  # type: ignore[operator]
    return (time.perf_counter() - t0) * 1000.0, res


def main() -> int:
    anchor_path = REPO_ROOT / "releases" / "aether-v6.3-anexelegktos" / "QUALIFICATION_ROOT_ANCHOR.json"
    anchor = json.loads(anchor_path.read_text(encoding="utf-8"))
    vec_zcar = REPO_ROOT / "cartridges" / "aether_vec_fma_v1.zcar"
    fft_zcar = REPO_ROOT / "cartridges" / "aether_fft1d_v1.zcar"

    # Warm filesystem read once then measure SDK verification & contained execution
    verify_ms, v_meta = timed_call(lambda: verify_zcar_bundle(vec_zcar, anchor))
    exec_vec_ms, exec_vec = timed_call(lambda: execute_zcar_vectors(vec_zcar, anchor, use_simd=False))
    exec_fft_ms, exec_fft = timed_call(lambda: execute_zcar_vectors(fft_zcar, anchor, use_simd=False))

    if exec_vec.get("verdict") != "PASS" or exec_fft.get("verdict") != "PASS":
        raise RuntimeError(f"Benchmark cartridge verification failed: {exec_vec} / {exec_fft}")

    # Standalone verifier timing (strict self-test mode without zip rebuild)
    verifier_py = REPO_ROOT / "releases" / "aether-v6.3-anexelegktos" / "ANEXELEGKTOS_INDEPENDENT_VERIFIER.py"
    t0 = time.perf_counter()
    ver_proc = subprocess.run(
        [sys.executable, "-O", "-B", str(verifier_py), "--self-test", "--strict"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    verifier_ms = (time.perf_counter() - t0) * 1000.0
    if ver_proc.returncode != 0:
        raise RuntimeError(f"Standalone verifier failed: {ver_proc.stderr}")

    compiler_metrics: dict[str, object] = {"available": False}
    if os.name == "posix" and shutil.which("make") and shutil.which("gcc"):
        with tempfile.TemporaryDirectory(prefix="zcc_bench_") as tmpdir:
            t_build0 = time.perf_counter()
            mk = subprocess.run(
                ["make", "zcc"],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
            build_ms = (time.perf_counter() - t_build0) * 1000.0
            if mk.returncode == 0 and (REPO_ROOT / "zcc").is_file():
                tmp_native = pathlib.Path(tmpdir) / "hello_c99"
                t_c0 = time.perf_counter()
                c_proc = subprocess.run(
                    ["./zcc", "examples/quickstart/hello_c99.c", "-lm", "-o", str(tmp_native)],
                    cwd=REPO_ROOT,
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                )
                c99_ms = (time.perf_counter() - t_c0) * 1000.0
                native_out = ""
                if c_proc.returncode == 0:
                    native_out = subprocess.check_output([str(tmp_native)], text=True, timeout=15).strip()

                tmp_wasm = pathlib.Path(tmpdir) / "vec_dot.wasm"
                t_w0 = time.perf_counter()
                w_proc = subprocess.run(
                    ["./zcc", "--target=wasm32", "-O2", "examples/quickstart/vec_dot_wasm.c", "-o", str(tmp_wasm)],
                    cwd=REPO_ROOT,
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                )
                wasm_ms = (time.perf_counter() - t_w0) * 1000.0
                if c_proc.returncode != 0 or w_proc.returncode != 0:
                    raise RuntimeError(
                        f"ZCC benchmark compile failed: c99={c_proc.returncode} wasm={w_proc.returncode}"
                    )
                compiler_metrics = {
                    "available": True,
                    "make_zcc_ms": round(build_ms, 2),
                    "compile_hello_c99_ms": round(c99_ms, 2),
                    "hello_c99_output": native_out,
                    "compile_vec_dot_wasm32_ms": round(wasm_ms, 2),
                    "vec_dot_wasm_bytes": tmp_wasm.stat().st_size,
                }

    out = {
        "BENCH_QUICKSTART": "PASS",
        "platform": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        },
        "metrics_ms": {
            "sdk_verify_vec_fma_bundle": round(verify_ms, 2),
            "sdk_exec_vec_fma_64_checks": round(exec_vec_ms, 2),
            "sdk_exec_fft1d_496_checks": round(exec_fft_ms, 2),
            "standalone_verifier_selftest_strict": round(verifier_ms, 2),
        },
        "cartridges": {
            "vec_fma_kernel": v_meta["manifest"]["kernel"]["id"],
            "vec_fma_checks": int(exec_vec.get("checks", 0)),
            "fft1d_checks": int(exec_fft.get("checks", 0)),
        },
        "compiler_linux": compiler_metrics,
    }
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
