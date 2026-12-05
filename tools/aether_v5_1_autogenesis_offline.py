#!/usr/bin/env python3
"""ZKAEDI AETHER v5.1.0 ("ATHANASIA II") — AUTOGENESIS II + ANASTASIS + Isolated Network-Denied Reconstruction.

Clean-room rebuilds ZCC (GCC + Clang DDC + Stage2==Stage3 self-host), compiles scalar/SIMD128 kernels AND
FIPS 204 ML-DSA-65 C99 WASM32 engine with reconstructed ./zcc2, and verifies byte-for-byte SHA-256 identity.
ZERO Python assert statements.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKER_DIR = ROOT / "workers" / "aether-v5-1-athanasia"
SRC_DIR = WORKER_DIR / "src"
RELEASE_DIR = ROOT / "releases" / "aether-v5.1-athanasia"
V3_DIR = ROOT / "releases" / "aether-v3.0-apotheosis"
V4_DIR = ROOT / "releases" / "aether-v4.0-pantodynamis"
V501_DIR = ROOT / "releases" / "aether-v5.0-athanasia"

PROTECTED_BASELINES = {
    "part0_pp.c": "5bfb912ae7ab5c875513e0bafe375efd3a4064f02991b249fa9a6346de7924ac",
    "part1.c": "47f2cefc28a65d94fd1f539a007462f95d9b3cbf89e422336c83e53cca06f800",
    "part2.c": "7a06464bd10584eb3c6aa4bc5e7b9880f6fce8166cac4f0702e9226e52fa3dc7",
    "part3.c": "3fc41e5c1d4af40b185b877262272aff1081e2bf4a6301595567bcc65fdd74c1",
    "part4.c": "3f20b400953ecb1e97d35aed0caac31b28dcb2366afbcd2b89942ba525d08eeb",
    "part5.c": "f77b73eb74a7b45b03bd819e5815095a143567ce7cca4308f7f3d1d909a9a9c5",
    "part6_wasm.c": "13b7db5f3aa384f43d78b699c3b3e7c21c13088e1225f1db4bd6963de62c6092",
    "src/wasm_emit.c": "e8f94b80d9c8a0b5211ae689c03c5e9a46b760002da405d772d22dc0326f9236",
    "BOOTSTRAP_BASELINES.tsv": "01eb459fd12b66fbd12e4879993677ef3453a4b46e6137325143293c1250575d",
}


def fail_if(cond: bool, msg: str) -> None:
    if cond:
        raise RuntimeError(f"AUTOGENESIS_II_FAIL: {msg}")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def canonical_json(obj: object) -> str:
    return json.dumps(obj, separators=(",", ":"), sort_keys=True, ensure_ascii=False)


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def run_network_isolation_negative_control() -> dict:
    """Constraint #8: attempt intentional outbound TCP/UDP connections and fail closed if any succeed."""
    probes = [
        ("tcp", "1.1.1.1", 443),
        ("tcp", "8.8.8.8", 53),
    ]
    results = []
    for proto, host, port in probes:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(1.5)
        blocked = False
        detail = ""
        try:
            s.connect((host, port))
            blocked = False
            detail = "UNEXPECTED_CONNECT_SUCCEEDED"
        except OSError as exc:
            blocked = True
            detail = f"{type(exc).__name__}:{exc.errno}"
        finally:
            s.close()
        fail_if(not blocked, f"Network isolation negative control FAILED: outbound connect to {host}:{port} succeeded!")
        results.append({"proto": proto, "target": f"{host}:{port}", "blocked": blocked, "error": detail})
    return {"network_isolation_enforced": True, "negative_control_probes": results}


def verify_protected_and_frozen_baselines(base_dir: Path) -> dict:
    prot = {}
    for rel, exp in PROTECTED_BASELINES.items():
        act = sha256_file(base_dir / rel)
        fail_if(act != exp, f"Protected compiler baseline mismatch: {rel} ({act} != {exp})")
        prot[rel] = act
    frozen_counts = {}
    for label, sub in (("v3.0", "releases/aether-v3.0-apotheosis"), ("v4.0", "releases/aether-v4.0-pantodynamis"), ("v5.0.1", "releases/aether-v5.0-athanasia")):
        d = base_dir / sub
        sums = d / "SHA256SUMS"
        fail_if(not sums.exists(), f"Missing frozen {label} SHA256SUMS at {sums}")
        n = 0
        for raw in sums.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line:
                continue
            exp_h, rel = line.split(None, 1)
            fp = d / rel.strip().lstrip("*")
            fail_if(not fp.exists() or sha256_file(fp) != exp_h, f"Frozen {label} drift on {rel}")
            n += 1
        frozen_counts[label] = n
    return {"protected_hashes": prot, "frozen_releases_verified": frozen_counts}


def compute_compiler_closure(base_dir: Path) -> dict:
    mk = (base_dir / "Makefile").read_text(encoding="utf-8")
    parts = re.search(r"^PARTS\s*=\s*(.+)$", mk, re.M).group(1).split()
    passes = re.search(r"^PASSES\s*=\s*(.+)$", mk, re.M).group(1).split()
    inc_re = re.compile(r'^\s*#\s*include\s*"([^"]+)"', re.M)

    visited: set[str] = set()
    root_res = base_dir.resolve()
    queue = list(parts) + list(passes) + ["sync_bridge.py"]
    while queue:
        raw_rel = queue.pop(0)
        p = (base_dir / raw_rel).resolve()
        if not p.is_file():
            continue
        rel = p.relative_to(root_res).as_posix()
        if rel in visited:
            continue
        visited.add(rel)
        if p.suffix in (".c", ".h", ".inc"):
            txt = p.read_text(encoding="utf-8", errors="ignore")
            for m in inc_re.finditer(txt):
                inc = m.group(1)
                for cand in (p.parent / inc, base_dir / inc, base_dir / "include" / inc, base_dir / "src" / inc):
                    rc = cand.resolve()
                    if rc.is_file():
                        cp = rc.relative_to(root_res).as_posix()
                        if cp not in visited:
                            queue.append(cp)
                        break

    file_hashes = {rel: sha256_file(base_dir / rel) for rel in sorted(visited)}
    closure_sha = hashlib.sha256(canonical_json(file_hashes).encode("utf-8")).hexdigest()
    return {
        "file_count": len(file_hashes),
        "parts": parts,
        "passes": passes,
        "closure_sha256": closure_sha,
        "files": file_hashes,
    }


def _find_wasm_validate() -> str | None:
    cand = shutil.which("wasm-validate")
    if cand:
        return cand
    for p in ("/home/ZKAEDI/.local/wabt/usr/bin/wasm-validate", "/usr/bin/wasm-validate"):
        if Path(p).exists():
            return p
    return None


def clean_room_rebuild(base_dir: Path, closure: dict) -> dict:
    fail_if(os.name != "posix", "Clean-room Linux GCC/Clang self-host rebuild must execute on Linux")
    t0 = time.perf_counter()
    scalar_expected = sha256_file(base_dir / "workers" / "aether-v5-1-athanasia" / "src" / "wasm" / "aether_v5_scalar.wasm")
    simd_expected = sha256_file(base_dir / "workers" / "aether-v5-1-athanasia" / "src" / "wasm" / "aether_v5_simd128.wasm")
    mldsa_expected = sha256_file(base_dir / "tools" / "crypto" / "zcc_mldsa65_edge_suite_zcc.wasm")
    wasm_val = _find_wasm_validate()

    work = Path(tempfile.mkdtemp(prefix="aether_v51_anastasis_"))
    try:
        for rel in closure["files"]:
            dst = work / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(base_dir / rel, dst)

        (work / "kernel").mkdir(exist_ok=True)
        shutil.copy2(base_dir / "workers/aether-v5-1-athanasia/kernel/aether_v5_kernels.c", work / "kernel/aether_v5_kernels.c")
        shutil.copy2(base_dir / "workers/aether-v5-1-athanasia/kernel/aether_v5_native_driver.c", work / "kernel/aether_v5_native_driver.c")
        (work / "crypto").mkdir(exist_ok=True)
        shutil.copy2(base_dir / "tools/crypto/zcc_mldsa65_edge_suite.c", work / "crypto/zcc_mldsa65_edge_suite.c")

        subprocess.check_call([sys.executable, "sync_bridge.py", "part1.c", "zcc_ast_bridge_constants.h", "zcc_ast_bridge_asserts.inc"], cwd=work, stdout=subprocess.DEVNULL)
        with (work / "zcc.c").open("wb") as outf:
            for pf in closure["parts"]:
                outf.write((work / pf).read_bytes())

        cflags = ["-O0", "-w", "-fno-asynchronous-unwind-tables", "-g0", "-DZCC_REAL_TELEMETRY", "-Iinclude", "-I.", "-Dmain=zcc_main"]
        log("Compiling clean-room stage-1 ZCC with gcc and clang (DDC)...")
        subprocess.check_call(["gcc"] + cflags + ["-o", "zcc_gcc", "zcc.c"] + closure["passes"] + ["-lm"], cwd=work, stderr=subprocess.DEVNULL)
        subprocess.check_call(["clang"] + cflags + ["-o", "zcc_clang", "zcc.c"] + closure["passes"] + ["-lm"], cwd=work, stderr=subprocess.DEVNULL)

        subprocess.check_call(["./zcc_gcc", "-S", "zcc.c", "-o", "s2_gcc.s"], cwd=work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.check_call(["./zcc_clang", "-S", "zcc.c", "-o", "s2_clang.s"], cwd=work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.check_call(["./zcc_gcc", "zcc.c", "-o", "zcc2"], cwd=work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.check_call(["./zcc_gcc", "-S", "zcc.c", "-o", "zcc2.s"], cwd=work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.check_call(["./zcc2", "-S", "zcc.c", "-o", "zcc3.s"], cwd=work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        h_gcc = sha256_file(work / "s2_gcc.s")
        h_clang = sha256_file(work / "s2_clang.s")
        h_zcc2 = sha256_file(work / "zcc2.s")
        h_zcc3 = sha256_file(work / "zcc3.s")
        fail_if(not (h_gcc == h_clang == h_zcc2 == h_zcc3), f"DDC/Self-host assembly mismatch: gcc={h_gcc} clang={h_clang} zcc2={h_zcc2} zcc3={h_zcc3}")

        log("Rebuilding scalar, SIMD128, and FIPS 204 ML-DSA-65 WASMs using reconstructed ./zcc2...")
        for tag, cc_bin in (("selfhost_zcc2", "./zcc2"), ("clang_zcc", "./zcc_clang")):
            subprocess.check_call([cc_bin, "--target=wasm32", "--wasm-max-pages=16", "-DAETHER_WASM=1", "-DAETHER_USE_SIMD128=0", "kernel/aether_v5_kernels.c", "-o", f"{tag}_scalar.wasm"], cwd=work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.check_call([cc_bin, "--target=wasm32", "-msimd128", "--wasm-max-pages=16", "-DAETHER_WASM=1", "-DAETHER_USE_SIMD128=1", "kernel/aether_v5_kernels.c", "-o", f"{tag}_simd128.wasm"], cwd=work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.check_call([cc_bin, "--target=wasm32", "-O2", "crypto/zcc_mldsa65_edge_suite.c", "-o", f"{tag}_mldsa65.wasm"], cwd=work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if wasm_val:
                for wf in (f"{tag}_scalar.wasm", f"{tag}_simd128.wasm", f"{tag}_mldsa65.wasm"):
                    subprocess.check_call([wasm_val, wf], cwd=work)

        rebuilt = {
            "selfhost_zcc2_scalar": sha256_file(work / "selfhost_zcc2_scalar.wasm"),
            "selfhost_zcc2_simd128": sha256_file(work / "selfhost_zcc2_simd128.wasm"),
            "selfhost_zcc2_mldsa65": sha256_file(work / "selfhost_zcc2_mldsa65.wasm"),
            "clang_zcc_scalar": sha256_file(work / "clang_zcc_scalar.wasm"),
            "clang_zcc_simd128": sha256_file(work / "clang_zcc_simd128.wasm"),
            "clang_zcc_mldsa65": sha256_file(work / "clang_zcc_mldsa65.wasm"),
        }
        fail_if(rebuilt["selfhost_zcc2_scalar"] != scalar_expected or rebuilt["clang_zcc_scalar"] != scalar_expected, f"Scalar WASM byte mismatch: {rebuilt['selfhost_zcc2_scalar']} vs {scalar_expected}")
        fail_if(rebuilt["selfhost_zcc2_simd128"] != simd_expected or rebuilt["clang_zcc_simd128"] != simd_expected, f"SIMD128 WASM byte mismatch: {rebuilt['selfhost_zcc2_simd128']} vs {simd_expected}")
        fail_if(rebuilt["selfhost_zcc2_mldsa65"] != mldsa_expected or rebuilt["clang_zcc_mldsa65"] != mldsa_expected, f"ML-DSA-65 WASM byte mismatch: {rebuilt['selfhost_zcc2_mldsa65']} vs {mldsa_expected}")

        # Native 17-kernel reference parity across zcc2 native, gcc -O2, clang -O2
        drv_args = ["--iterations", "150", "--fast-iterations", "1500", "--hamil-iterations", "300", "--micro-iterations", "25000", "--warmup", "10", "--seed", "1337"]
        subprocess.check_call(["./zcc2", "-S", "kernel/aether_v5_native_driver.c", "-o", "drv_zcc2.s"], cwd=work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.check_call(["gcc", "-O0", "-no-pie", "drv_zcc2.s", "-lm", "-o", "drv_zcc2"], cwd=work)
        subprocess.check_call(["gcc", "-O2", "-ffp-contract=off", "-std=c99", "kernel/aether_v5_native_driver.c", "-lm", "-o", "drv_gcc"], cwd=work)
        subprocess.check_call(["clang", "-O2", "-ffp-contract=off", "-std=c99", "kernel/aether_v5_native_driver.c", "-lm", "-o", "drv_clang"], cwd=work)

        res_zcc = json.loads(subprocess.check_output(["./drv_zcc2"] + drv_args, cwd=work, text=True))
        res_gcc = json.loads(subprocess.check_output(["./drv_gcc"] + drv_args, cwd=work, text=True))
        res_clang = json.loads(subprocess.check_output(["./drv_clang"] + drv_args, cwd=work, text=True))

        kz = res_zcc["kernels"]
        kg = res_gcc["kernels"]
        kc = res_clang["kernels"]
        fail_if(len(kz) != 17, f"Expected 17 native kernels, got {len(kz)}")
        for kname in kz:
            sz, sg, sc = kz[kname]["sha256"], kg[kname]["sha256"], kc[kname]["sha256"]
            fail_if(not (sz == sg == sc), f"Native differential mismatch on {kname}: zcc2={sz} gcc={sg} clang={sc}")

        elapsed_sec = round(time.perf_counter() - t0, 3)
        return {
            "version": "5.1.0",
            "codename": "ATHANASIA-II",
            "compiler_closure_files": closure["file_count"],
            "compiler_closure_sha256": closure["closure_sha256"],
            "ddc_assembly_sha256": h_gcc,
            "selfhost_stage2_stage3_identical": True,
            "ddc_gcc_clang_identical": True,
            "wasm_validate_used": bool(wasm_val),
            "wasm_byte_identical_scalar": True,
            "wasm_byte_identical_simd128": True,
            "wasm_byte_identical_mldsa65": True,
            "wasm_sha256s": {
                "scalar": scalar_expected,
                "simd128": simd_expected,
                "mldsa65": mldsa_expected,
            },
            "native_17_kernel_parity": True,
            "reconstruction_seconds": elapsed_sec,
            "VERDICT": "PASS",
        }
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="AUTOGENESIS II + ANASTASIS Offline Clean-Room Compiler & WASM Reconstructor")
    ap.add_argument("--base-dir", type=Path, default=ROOT)
    ap.add_argument("--output", type=Path, default=RELEASE_DIR / "AUTOGENESIS_II_OFFLINE_REPORT.json")
    ap.add_argument("--anastasis-output", type=Path, default=RELEASE_DIR / "ANASTASIS_OFFLINE_REBUILD_REPORT.json")
    ap.add_argument("--verify-network-denied", action="store_true")
    args = ap.parse_args()

    base_dir = args.base_dir.resolve()
    net_report = run_network_isolation_negative_control() if args.verify_network_denied else {"network_isolation_enforced": False, "note": "Run inside unshare -n --verify-network-denied for network denial check"}
    baselines = verify_protected_and_frozen_baselines(base_dir)
    closure = compute_compiler_closure(base_dir)
    rebuild = clean_room_rebuild(base_dir, closure)

    report = {
        "schema": "ZKAEDI_AETHER_V5_1_AUTOGENESIS_II_REPORT",
        "version": "5.1.0",
        "network_isolation": net_report,
        "baselines": baselines,
        "reconstruction": rebuild,
        "VERDICT": "PASS",
    }
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.anastasis_output:
        args.anastasis_output.parent.mkdir(parents=True, exist_ok=True)
        args.anastasis_output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
