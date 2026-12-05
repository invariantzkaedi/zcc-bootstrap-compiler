#!/usr/bin/env python3
"""
ERGASTERION II + METRON V — .zcar SDK Verification & Hard WASM Containment Harness.
Tests Python (`sdk/zcar_sdk.py`) and Node ESM (`sdk/zcar_sdk.mjs`) on both cartridges
and synthesized adversarial WASMs (infinite loop, memory.grow OOM, declared OOM, host import).
Zero Python assert statements per ZCC-EF-0.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sdk"))
sys.path.insert(0, str(ROOT / "tools"))

import aether_v6_kleidokrator_ii as k2  # noqa: E402
import zcar_sdk as zpy  # noqa: E402

REPORT_PATH = ROOT / "releases" / "aether-v6.1-axiokrator" / "ERGASTERION_II_METRON_V_REPORT.json"


def require(cond: bool, msg: str) -> None:
    if not cond:
        raise RuntimeError(msg)


def _leb(u: int) -> bytes:
    out = bytearray()
    while True:
        b = u & 0x7F
        u >>= 7
        if u:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _sec(sec_id: int, payload: bytes) -> bytes:
    return bytes([sec_id]) + _leb(len(payload)) + payload


def _name(s: str) -> bytes:
    b = s.encode("utf-8")
    return _leb(len(b)) + b


def _wasm_module(sections: list[tuple[int, bytes]]) -> bytes:
    out = bytearray(b"\x00asm\x01\x00\x00\x00")
    for sid, payload in sections:
        out += _sec(sid, payload)
    return bytes(out)


def build_infinite_loop_wasm() -> bytes:
    # type 0: () -> ()
    t_sec = bytes([1, 0x60, 0x00, 0x00])
    f_sec = bytes([1, 0x00])
    e_sec = bytes([1]) + _name("spin") + bytes([0x00, 0x00])
    # body: loop (void=0x40) br 0 end end
    body = bytes([0x00, 0x03, 0x40, 0x0C, 0x00, 0x0B, 0x0B])
    c_sec = bytes([1]) + _leb(len(body)) + body
    return _wasm_module([(1, t_sec), (3, f_sec), (7, e_sec), (10, c_sec)])


def build_memory_grow_wasm() -> bytes:
    # type 0: () -> (i32)
    t_sec = bytes([1, 0x60, 0x00, 0x01, 0x7F])
    f_sec = bytes([1, 0x00])
    # memory initial=1 page (unbounded so Node checks runtime blowup, Wasmtime returns -1 -> unreachable)
    m_sec = bytes([1, 0x00, 0x01])
    e_sec = (
        bytes([2])
        + _name("memory") + bytes([0x02, 0x00])
        + _name("blow_mem") + bytes([0x00, 0x00])
    )
    # i32.const 512 (0x41 0x80 0x04), memory.grow 0 (0x40 0x00), i32.const -1 (0x41 0x7F), i32.eq (0x46),
    # if (0x04 0x40) unreachable (0x00) end (0x0B), i32.const 0 (0x41 0x00), end (0x0B)
    body = bytes([0x00, 0x41, 0x80, 0x04, 0x40, 0x00, 0x41, 0x7F, 0x46, 0x04, 0x40, 0x00, 0x0B, 0x41, 0x00, 0x0B])
    c_sec = bytes([1]) + _leb(len(body)) + body
    return _wasm_module([(1, t_sec), (3, f_sec), (5, m_sec), (7, e_sec), (10, c_sec)])


def build_declared_oom_wasm() -> bytes:
    # declares initial=512 pages (32 MiB) > 1 MiB budget
    t_sec = bytes([1, 0x60, 0x00, 0x01, 0x7F])
    f_sec = bytes([1, 0x00])
    m_sec = bytes([1, 0x00]) + _leb(512)
    e_sec = bytes([1]) + _name("noop") + bytes([0x00, 0x00])
    body = bytes([0x00, 0x41, 0x00, 0x0B])
    c_sec = bytes([1]) + _leb(len(body)) + body
    return _wasm_module([(1, t_sec), (3, f_sec), (5, m_sec), (7, e_sec), (10, c_sec)])


def build_host_import_wasm() -> bytes:
    t_sec = bytes([1, 0x60, 0x01, 0x7F, 0x01, 0x7F])
    # import 1: env.host_leak (func type 0)
    i_sec = bytes([1]) + _name("env") + _name("host_leak") + bytes([0x00, 0x00])
    e_sec = bytes([1]) + _name("host_leak") + bytes([0x00, 0x00])
    return _wasm_module([(1, t_sec), (2, i_sec), (7, e_sec)])


def run_node_trap_test(node_bin: str, wasm_path: Path, export_name: str, max_mem: int, max_ms: int) -> tuple[bool, str]:
    res = subprocess.run(
        [node_bin, str(ROOT / "sdk" / "zcar_sdk.mjs"), "--raw-wasm", str(wasm_path), export_name, str(max_mem), str(max_ms), "[]"],
        capture_output=True,
        text=True,
        timeout=max(5, (max_ms // 1000) + 5),
    )
    trapped = res.returncode != 0
    msg = (res.stderr or res.stdout or "").strip()
    return trapped, msg


def run_node_zcar(node_bin: str, zcar_path: Path, anchor_path: Path, variant: str) -> dict:
    res = subprocess.run(
        [node_bin, str(ROOT / "sdk" / "zcar_sdk.mjs"), "--verify-and-run-vectors", str(zcar_path), str(anchor_path), variant],
        capture_output=True,
        text=True,
        timeout=30,
    )
    require(res.returncode == 0, f"Node zcar_sdk.mjs failed on {zcar_path.name} ({variant}): {res.stderr}\n{res.stdout}")
    return k2.json_loads_strict(res.stdout)


def main() -> int:
    ap = argparse.ArgumentParser(description="ERGASTERION II + METRON V")
    ap.add_argument("--output", type=Path, default=REPORT_PATH)
    args = ap.parse_args()
    out_path = args.output
    doc_spec = ROOT / "docs" / "ZCAR_SPEC_V1.md"
    rel_spec = ROOT / "releases" / "aether-v6.1-axiokrator" / "ZCAR_SPEC_V1.md"
    require(doc_spec.is_file() and rel_spec.is_file(), "Missing ZCAR_SPEC_V1.md")
    require(doc_spec.read_bytes() == rel_spec.read_bytes(), "docs/ZCAR_SPEC_V1.md != release ZCAR_SPEC_V1.md")

    anchor_path = ROOT / "releases" / "aether-v6.0-autokrator" / "QUALIFICATION_ROOT_ANCHOR.json"
    anchor = k2.json_loads_strict(anchor_path.read_text(encoding="utf-8"))
    node_bin = zpy._find_node_bin()
    require(node_bin is not None, "Node.js binary not found")

    vec_zcar = ROOT / "cartridges" / "aether_vec_fma_v1.zcar"
    fft_zcar = ROOT / "cartridges" / "aether_fft1d_v1.zcar"

    # 1. Execute cartridges through Python SDK AND Node SDK (scalar + simd)
    py_vec = zpy.execute_zcar_vectors(vec_zcar, anchor, use_simd=False)
    py_fft = zpy.execute_zcar_vectors(fft_zcar, anchor, use_simd=False)
    node_vec_sc = run_node_zcar(node_bin, vec_zcar, anchor_path, "scalar")
    node_vec_sm = run_node_zcar(node_bin, vec_zcar, anchor_path, "simd")
    node_fft_sc = run_node_zcar(node_bin, fft_zcar, anchor_path, "scalar")
    node_fft_sm = run_node_zcar(node_bin, fft_zcar, anchor_path, "simd")

    require(py_vec["checks"] == 64 and node_vec_sc["checks"] == 64 and node_vec_sm["checks"] == 64, "vec_fma vector count mismatch")
    require(py_fft["checks"] == 496 and node_fft_sc["checks"] == 496 and node_fft_sm["checks"] == 496, "fft_1d vector count mismatch")

    # 2. Containment traps (both Python SDK and Node SDK)
    traps: dict[str, dict[str, object]] = {}
    work = Path(tempfile.mkdtemp(prefix="ergasterion_metron_"))
    try:
        cases = [
            ("infinite_loop_fuel_or_deadline_trap", build_infinite_loop_wasm(), "spin", 1048576, 250),
            ("memory_grow_over_budget_trap", build_memory_grow_wasm(), "blow_mem", 1048576, 1000),
            ("declared_over_memory_trap", build_declared_oom_wasm(), "noop", 1048576, 1000),
            ("forbidden_host_import_trap", build_host_import_wasm(), "host_leak", 1048576, 1000),
        ]
        for label, wbytes, exp_name, max_mem, max_ms in cases:
            py_trapped = False
            py_reason = ""
            try:
                zpy.execute_contained_wasm(
                    wbytes,
                    exp_name,
                    max_memory_bytes=max_mem,
                    max_runtime_ms=max_ms,
                    fuel_limit=50_000,
                )
            except zpy.WasmContainmentError as exc:
                py_trapped = True
                py_reason = str(exc)
            require(py_trapped, f"Python SDK failed to trap on {label}")

            wfile = work / f"{label}.wasm"
            wfile.write_bytes(wbytes)
            node_trapped, node_reason = run_node_trap_test(node_bin, wfile, exp_name, max_mem, max_ms)
            require(node_trapped, f"Node SDK failed to trap on {label}")

            traps[label] = {
                "python_trapped": True,
                "python_reason": py_reason,
                "node_trapped": True,
                "node_reason": node_reason[:240],
            }
    finally:
        shutil.rmtree(work, ignore_errors=True)

    plat_key = f"{platform.system().lower()}_py{sys.version_info.major}{sys.version_info.minor}"
    run_record = {
        "platform": platform.platform(),
        "os_name": os.name,
        "python": platform.python_version(),
        "wasmtime_available": zpy.has_wasmtime(),
        "cartridges": {
            "aether_vec_fma_v1": {
                "python_sdk": py_vec,
                "node_scalar": node_vec_sc,
                "node_simd128": node_vec_sm,
            },
            "aether_fft1d_v1": {
                "python_sdk": py_fft,
                "node_scalar": node_fft_sc,
                "node_simd128": node_fft_sm,
            },
        },
        "containment_traps": traps,
        "verdict": "PASS",
    }

    existing = {}
    if REPORT_PATH.is_file():
        try:
            existing = k2.json_loads_strict(REPORT_PATH.read_text(encoding="utf-8"))
        except Exception:
            existing = {}
    runs = dict(existing.get("platform_runs", {}))
    runs[plat_key] = run_record

    report = {
        "schema": "ZKAEDI_ERGASTERION_II_METRON_V_REPORT_V1",
        "version": "6.1.0",
        "authorities": ["ERGASTERION_II", "METRON_V"],
        "spec_sha256": zpy._sha256_hex(doc_spec.read_bytes()),
        "platform_runs": runs,
        "verdict": "PASS",
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes((json.dumps(report, indent=2) + "\n").encode("utf-8"))
    print(json.dumps({"ergasterion_metron": "PASS", "platform_key": plat_key, "wasmtime": zpy.has_wasmtime(), "traps": list(traps.keys())}, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
